"""Fetch prices for the five markets and write public/data/prices.json.

Run:  python3 market-watch/feed/fetch.py [--out PATH]

Sources (free, no key):
  * Yahoo Finance via the open-source `yfinance` library: all five markets.
  * Financial Times price history: a second, published source for all five.
    It cross-checks Yahoo and fills a day Yahoo leaves blank. If FT can't be
    reached the update carries on with what it has.

Rules (see feed/closes.py):
  * Never estimate or fill a missing price. Missing means "no data".
  * An ETF price only counts as a day's close if captured after that day's
    close; a published close always beats a saved one (differences are logged).
  * Saved real closes are kept when a source later leaves that day blank.
  * Out-of-date warnings use UK trading days (bank holidays, early closes).
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import re
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import calendar_uk as cal  # noqa: E402
import closes  # noqa: E402
import stats  # noqa: E402
from markets import (MARKETS, OVERLAP_NOTES,  # noqa: E402
                     WEEKLY_FALL_WARNING_PCT)

LONDON = ZoneInfo("Europe/London")
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "public" / "data" / "prices.json"
HISTORY_PERIOD = "6mo"          # enough for the 3M chart plus month totals
FT_TOLERANCE_GBP = 0.006        # FT shows 2 decimals, so allow rounding (+/- 0.005)
UA = "Mozilla/5.0 (market-watch personal feed)"
CONTEXT = [
    ("sp500", "S&P 500 index", "^GSPC", "points"),
    ("gold", "Gold futures (COMEX)", "GC=F", "US$ per ounce"),
]


# ---------------------------------------------------------------- Yahoo

def fetch_yahoo(symbol: str, allowed=("GBP", "GBp")) -> tuple[stats.Series, dict]:
    import yfinance as yf

    try:  # make yfinance raise instead of returning an empty table
        yf.config.debug.hide_exceptions = False
    except AttributeError:
        pass
    tk = yf.Ticker(symbol)
    hist = tk.history(period=HISTORY_PERIOD, interval="1d", auto_adjust=False, actions=False)
    meta = tk.history_metadata or {}
    currency = meta.get("currency")
    if currency not in allowed:
        raise ValueError(f"{symbol}: unexpected currency {currency!r}")
    divisor = 100.0 if currency == "GBp" else 1.0  # pence -> pounds

    series: stats.Series = []
    for ts, close in hist["Close"].items():
        if close is None or not math.isfinite(close) or close <= 0:
            continue  # a gap stays a gap
        series.append((ts.date(), round(float(close) / divisor, 6)))
    series.sort()
    # Yahoo occasionally repeats a date; keep the last value for each date.
    series = sorted(dict(series).items())

    market_time = meta.get("regularMarketTime")
    info = {
        "source_currency": currency,
        "market_time": (dt.datetime.fromtimestamp(market_time, LONDON).isoformat()
                        if isinstance(market_time, (int, float)) else None),
    }
    return series, info


def fetch_context() -> dict:
    """Reference levels shown next to bank forecasts (not one of the five markets)."""
    out = {}
    for key, label, symbol, unit in CONTEXT:
        try:
            series, _ = fetch_yahoo(symbol, allowed=("USD",))
            d, p = series[-1]
            out[key] = {"label": label, "symbol": symbol, "unit": unit, "value": p, "date": d}
        except Exception as exc:
            out[key] = {"label": label, "symbol": symbol, "unit": unit, "value": None,
                        "date": None, "error": f"{type(exc).__name__}: {exc}"}
    return out


# ---------------------------------------------------------------- FT (funds check)

def fetch_ft(code: str, kind: str = "fund") -> stats.Series:
    """FT's published daily closes, in pounds (pence pages are divided by 100)."""
    url = f"https://markets.ft.com/data/{'etfs' if kind == 'etf' else 'funds'}/tearsheet/historical?s={code}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        page = r.read().decode("utf-8", "replace")
    cur = re.search(r"Price \((GBP|GBX|GBp)\)", page)
    if not cur:
        raise ValueError("FT page is not priced in GBP/GBX or has changed layout")
    divisor = 1.0 if cur.group(1) == "GBP" else 100.0
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) < 5:
            continue
        m = re.search(r"[A-Z][a-z]+, ([A-Z][a-z]+ \d{1,2}, \d{4})", html.unescape(cells[0]))
        if not m:
            continue
        day = dt.datetime.strptime(m.group(1), "%B %d, %Y").date()
        close = float(re.sub(r"[^\d.]", "", html.unescape(cells[4])))
        out.append((day, round(close / divisor, 6)))
    if not out:
        raise ValueError("no rows found on FT page")
    return sorted(out)


def cross_check(yahoo: stats.Series, ft: stats.Series) -> dict:
    ft_by_date = dict(ft)
    shared = [(d, p) for d, p in yahoo if d in ft_by_date]
    if not shared:
        return {"source": "Financial Times", "status": "no_overlap",
                "ft_latest_date": ft[-1][0] if ft else None}
    checked = shared[-5:]
    bad = [(d, p, ft_by_date[d]) for d, p in checked if abs(p - ft_by_date[d]) > FT_TOLERANCE_GBP]
    result = {
        "source": "Financial Times",
        "status": "disagrees" if bad else "agrees",
        "dates_checked": len(checked),
        "latest_checked": checked[-1][0],
        "ft_latest_date": ft[-1][0],
        "ft_latest_price": ft[-1][1],
    }
    if bad:
        result["mismatches"] = [{"date": d, "yahoo": p, "ft": f} for d, p, f in bad]
    return result


# ---------------------------------------------------------------- build

def load_previous(path: Path) -> tuple[dict, dt.datetime | None]:
    try:
        data = json.loads(path.read_text())
        return {m["id"]: m for m in data["markets"]}, dt.datetime.fromisoformat(data["generated_at"])
    except Exception:
        return {}, None


def expected_date(kind: str, now: dt.datetime) -> dt.date:
    """The newest price date we should have by now (UK trading days)."""
    local = now.astimezone(LONDON)
    today = local.date()
    if kind == "etf" and cal.is_trading_day(today) and local.time() >= dt.time(8, 45):
        return today                       # trading has started (prices are 15 min delayed)
    return cal.previous_trading_day(today)  # funds publish a day's price that evening/next day


def build(out_path: Path, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(LONDON)
    previous, prev_at = load_previous(out_path)

    markets_out, all_series, warnings = [], {}, []

    for m in MARKETS:
        entry = {k: m[k] for k in ("id", "name", "short", "symbol", "isin", "kind", "pricing")}
        entry["currency"] = "GBP"
        prev = previous.get(m["id"]) or {}
        prev_history = [(dt.date.fromisoformat(d), p) for d, p in prev.get("history", [])]

        yahoo = None
        try:
            yahoo, info = fetch_yahoo(m["symbol"])
            entry.update(info)
            if not yahoo:
                raise ValueError("no prices returned")
        except Exception as exc:
            yahoo = None
            entry["error"] = f"Yahoo: {type(exc).__name__}: {exc}"

        ft = None
        if m.get("ft"):
            try:
                ft = fetch_ft(m["ft"], m["kind"])
            except Exception as exc:          # FT down: carry on with what we have, and say so
                entry["cross_check"] = {"source": "Financial Times", "status": "unavailable",
                                        "error": f"{type(exc).__name__}: {exc}"}
                warnings.append({"type": "ft_unavailable", "market": m["id"],
                                 "text": f"{m['short']}: FT couldn't be reached, so its prices weren't checked."})

        series, meta, corrections, notes = closes.merge(
            m["kind"], yahoo, ft, prev_history, prev.get("closes"), prev_at, now)
        entry["closes"] = meta
        if corrections:
            entry["corrections"] = corrections
            for c in corrections:
                print(f"CORRECTION {m['short']} {c['date']}: saved {c['saved']} -> published {c['published']} "
                      f"({c['source']}, difference {c['difference']:+})")
        if notes:
            entry["notes"] = notes
            for n in notes:
                print(f"NOTE {m['short']} {n}")
        if yahoo is None and series:
            entry["carried_over"] = True
        entry["fetched_at"] = now.isoformat(timespec="seconds") if yahoo else prev.get("fetched_at")
        if ft and yahoo:
            entry["cross_check"] = cross_check([(d, p) for d, p in yahoo
                                                if closes.is_final(m["kind"], d, now)], ft)

        if series:
            last_d, last_p = series[-1]
            entry["status"] = "ok"
            entry["price"] = last_p
            entry["price_date"] = last_d
            entry["price_is_close"] = bool(meta.get(last_d.isoformat(), {}).get("final", True))
            entry["move"] = stats.latest_move(series)
            entry["week"] = stats.change_over_days(series, 7)
            entry["history"] = series
            all_series[m["id"]] = series

            expected = expected_date(m["kind"], now)
            entry["expected_date"] = expected
            if last_d < expected:
                missing = cal.trading_days_between(last_d, expected) + 1
                warnings.append({"type": "old_price", "market": m["id"],
                                 "text": f"{m['short']}: latest price is from {last_d:%a %d %b}; "
                                         f"{expected:%a %d %b}'s is missing ({missing} trading day(s))."})
            wk = entry["week"]
            if wk and wk["pct"] <= WEEKLY_FALL_WARNING_PCT:
                warnings.append({"type": "weekly_fall", "market": m["id"],
                                 "text": f"{m['short']} is down {wk['pct']:.1f}% over the week "
                                         f"({wk['from_date']:%d %b} to {wk['to_date']:%d %b})."})
        else:
            entry["status"] = "no_data"
            entry["price"] = None
            entry["price_date"] = None
            warnings.append({"type": "no_data", "market": m["id"],
                             "text": f"{m['short']}: no data."})

        cc = entry.get("cross_check")
        if cc and cc["status"] == "disagrees":
            warnings.append({"type": "source_mismatch", "market": m["id"],
                             "text": f"{m['short']}: Yahoo and FT prices disagree; check before relying on it."})
        markets_out.append(entry)

    # Header: each market's own latest move, simple average (unweighted).
    moves = [e["move"]["pct"] for e in markets_out if e.get("move")]
    header = {
        "average_move_pct": (sum(moves) / len(moves)) if moves else None,
        "average_is_unweighted": True,
        "markets_in_average": len(moves),
        "up": sum(1 for x in moves if x > 0),
        "down": sum(1 for x in moves if x < 0),
        "flat": sum(1 for x in moves if x == 0),
        "no_data": sum(1 for e in markets_out if e["status"] == "no_data"),
    }

    complete = len(all_series) == len(MARKETS)
    data = {
        "schema": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "sources": [
            {"name": "Yahoo Finance (via yfinance)", "url": "https://finance.yahoo.com",
             "terms": "Personal, non-commercial use"},
            {"name": "Financial Times fund prices (cross-check)", "url": "https://markets.ft.com/data/funds"},
        ],
        "header": header,
        "totals": stats.aligned_totals(all_series) if complete else None,
        "charts": {
            "1M": stats.rebased(all_series, 1) if complete else None,
            "3M": stats.rebased(all_series, 3) if complete else None,
        },
        "warnings": warnings,
        "notes": OVERLAP_NOTES,
        "context": fetch_context(),
        "markets": markets_out,
    }
    return data


def to_json(obj):
    if isinstance(obj, (dt.date, dt.datetime)):
        return obj.isoformat()
    raise TypeError(type(obj))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    data = build(args.out)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, default=to_json, indent=1))
    tmp.replace(args.out)

    for e in data["markets"]:
        if e["status"] == "ok":
            mv = e["move"]["pct"] if e.get("move") else float("nan")
            cc = e.get("cross_check", {}).get("status", "-")
            flag = " (carried over)" if e.get("carried_over") else ""
            print(f"{e['short']:<14} £{e['price']:>10.4f}  {e['price_date']}  {mv:+6.2f}%  check:{cc}{flag}")
        else:
            print(f"{e['short']:<14} no data  ({e.get('error')})")
    for w in data["warnings"]:
        print("WARNING:", w["text"])
    ok = sum(e["status"] == "ok" for e in data["markets"])
    print(f"wrote {args.out} ({ok}/{len(data['markets'])} markets)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
