"""Pure calculations on price series. No network, no guessing.

A series is a list of (date, price) tuples sorted by date, holding only real
prices. Nothing here fills a gap or estimates a missing price: if a value
cannot be worked out from real prices it comes back as None ("no data").
"""
from __future__ import annotations

import datetime as dt
from statistics import mean

import numpy as np

Series = list[tuple[dt.date, float]]


def pct(new: float, old: float) -> float:
    return (new / old - 1.0) * 100.0


def latest_move(series: Series) -> dict | None:
    """Change between a market's own last two prices."""
    if len(series) < 2:
        return None
    (d0, p0), (d1, p1) = series[-2], series[-1]
    return {"from_date": d0, "to_date": d1, "from_price": p0, "to_price": p1, "pct": pct(p1, p0)}


def price_on_or_before(series: Series, day: dt.date) -> tuple[dt.date, float] | None:
    best = None
    for d, p in series:
        if d <= day:
            best = (d, p)
        else:
            break
    return best


def common_dates(all_series: dict[str, Series]) -> list[dt.date]:
    """Dates on which every market has a real price."""
    sets = [set(d for d, _ in s) for s in all_series.values() if s]
    if not sets or len(sets) < len(all_series):
        return []
    return sorted(set.intersection(*sets))


def minus_months(day: dt.date, months: int) -> dt.date:
    y, m = divmod(day.month - 1 - months, 12)
    year, month = day.year + y, m + 1
    for d in (day.day, 30, 29, 28):
        try:
            return dt.date(year, month, d)
        except ValueError:
            continue
    raise ValueError(day)


def aligned_totals(all_series: dict[str, Series]) -> dict | None:
    """Today / week / month changes measured between the SAME dates for every market.

    `as_of` is the latest date all markets share. Each period compares it with the
    latest shared date on or before the period's start.
    """
    dates = common_dates(all_series)
    if len(dates) < 2:
        return None
    as_of = dates[-1]
    targets = {
        "today": dates[-2],
        "week": _last_on_or_before(dates, as_of - dt.timedelta(days=7)),
        "month": _last_on_or_before(dates, minus_months(as_of, 1)),
    }
    out: dict = {"as_of": as_of}
    for period, start in targets.items():
        if start is None:
            out[period] = None
            continue
        per = {}
        for mid, s in all_series.items():
            lookup = dict(s)
            per[mid] = pct(lookup[as_of], lookup[start])
        out[period] = {"from_date": start, "to_date": as_of, "pct": per,
                       "average_pct": mean(per.values())}
    return out


def _last_on_or_before(dates: list[dt.date], day: dt.date) -> dt.date | None:
    earlier = [d for d in dates if d <= day]
    return earlier[-1] if earlier else None


def rebased(all_series: dict[str, Series], months: int) -> dict | None:
    """Each market's change in % from a shared start date, so all start at 0%.

    The start is the first date all markets share inside the window. After it,
    each market keeps only its own real prices, so a fund priced a day later
    simply has its last point a day earlier. Gaps are left as gaps.
    """
    dates = common_dates(all_series)
    if not dates:
        return None
    window_start = minus_months(dates[-1], months)
    inside = [d for d in dates if d >= window_start]
    if not inside:
        return None
    start = inside[0]
    series_out = {}
    for mid, s in all_series.items():
        base = dict(s)[start]
        series_out[mid] = [(d, pct(p, base)) for d, p in s if d >= start]
    return {"start_date": start, "series": series_out}


def change_over_days(series: Series, days: int) -> dict | None:
    """A market's own change over the last `days` calendar days."""
    if not series:
        return None
    end_d, end_p = series[-1]
    start = price_on_or_before(series, end_d - dt.timedelta(days=days))
    if start is None:
        return None
    return {"from_date": start[0], "to_date": end_d, "pct": pct(end_p, start[1])}


def business_days_behind(price_date: dt.date, today: dt.date) -> int:
    """Weekdays strictly between the price date and today: days with no new price.

    A Friday price seen on Monday is 0 behind; seen on Tuesday it is 1 behind.
    """
    start = price_date + dt.timedelta(days=1)
    if start >= today:
        return 0
    return int(np.busday_count(start, today))
