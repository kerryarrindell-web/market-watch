"""UK (London Stock Exchange) trading days, closes and early closes.

England & Wales bank holidays are worked out from rules (with weekend
substitutes); one-off extra holidays can be added to EXTRA_HOLIDAYS.
Regular close 16:30; early close 12:30 on Christmas Eve and New Year's Eve
when they fall on a weekday. Daily-priced UK funds use the same business days.
public/app.js carries the same rules for the app's warnings.
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
REGULAR_CLOSE = dt.time(16, 30)
EARLY_CLOSE = dt.time(12, 30)
EXTRA_HOLIDAYS: set[dt.date] = set()   # one-off bank holidays (e.g. a coronation)


def easter_sunday(year: int) -> dt.date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(year, month, day)


def _first_monday(year: int, month: int) -> dt.date:
    d = dt.date(year, month, 1)
    return d + dt.timedelta(days=(7 - d.weekday()) % 7)


def _last_monday(year: int, month: int) -> dt.date:
    d = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=d.weekday())


@lru_cache(maxsize=None)
def bank_holidays(year: int) -> frozenset[dt.date]:
    easter = easter_sunday(year)
    days = {easter - dt.timedelta(days=2), easter + dt.timedelta(days=1),
            _first_monday(year, 5), _last_monday(year, 5), _last_monday(year, 8)}
    # New Year's Day, moved to Monday if at a weekend
    ny = dt.date(year, 1, 1)
    days.add(ny + dt.timedelta(days={5: 2, 6: 1}.get(ny.weekday(), 0)))
    # Christmas Day and Boxing Day, with substitutes
    xmas, boxing = dt.date(year, 12, 25), dt.date(year, 12, 26)
    if xmas.weekday() == 5:            # Sat: Mon 27 and Tue 28
        days |= {dt.date(year, 12, 27), dt.date(year, 12, 28)}
    elif xmas.weekday() == 6:          # Sun: Mon 26 and Tue 27
        days |= {dt.date(year, 12, 26), dt.date(year, 12, 27)}
    elif xmas.weekday() == 4:          # Fri: Boxing Day (Sat) moves to Mon 28
        days |= {xmas, dt.date(year, 12, 28)}
    else:
        days |= {xmas, boxing}
    return frozenset(days | {d for d in EXTRA_HOLIDAYS if d.year == year})


def is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in bank_holidays(d.year)


def close_time(d: dt.date) -> dt.time:
    early = (d.month, d.day) in ((12, 24), (12, 31))
    return EARLY_CLOSE if early else REGULAR_CLOSE


def close_at(d: dt.date) -> dt.datetime:
    return dt.datetime.combine(d, close_time(d), LONDON)


def previous_trading_day(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while not is_trading_day(d):
        d -= dt.timedelta(days=1)
    return d


def trading_days_between(after: dt.date, before: dt.date) -> int:
    """Trading days strictly after `after` and strictly before `before`."""
    n, d = 0, after + dt.timedelta(days=1)
    while d < before:
        n += is_trading_day(d)
        d += dt.timedelta(days=1)
    return n
