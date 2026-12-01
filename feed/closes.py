"""Combine Yahoo, FT and previously saved prices into one dated price history.

Rules (nothing is ever estimated or filled in):
  * An ETF price for day D counts as that day's CLOSE only if it was captured
    after D's market close (plus a short delay for the closing auction and data
    delay). Earlier captures are intraday prices: shown as the latest price on D,
    but never kept as D's close.
  * Daily-priced funds publish one price (NAV) per day, so any capture is final.
  * A published close (Yahoo, then FT) always wins over a saved one. If it
    differs from what we saved, the published figure is used and the difference
    is logged.
  * If Yahoo leaves a day blank: use FT's published close for that day; if FT
    has none (or can't be reached), keep our saved close only if it was a
    proper close; otherwise the day stays a gap ("no data").
"""
from __future__ import annotations

import datetime as dt

import calendar_uk as cal

LONDON = cal.LONDON
SETTLE = dt.timedelta(minutes=20)       # closing auction + delayed-data allowance
TOLERANCE = 0.006                       # FT shows 2 decimals (pence for SGLN)
META_DAYS = 45                          # how long per-day source notes are kept


def final_after(d: dt.date) -> dt.datetime:
    return cal.close_at(d) + SETTLE


def is_final(kind: str, d: dt.date, captured: dt.datetime) -> bool:
    return kind == "fund" or captured >= final_after(d)


def merge(kind: str, yahoo, ft, prev_history, prev_meta, prev_at, now):
    """Returns (history [(date, price)], meta {iso: {...}}, corrections [...], notes [...]).

    yahoo / ft: [(date, price)] with blanks already removed, or None if unavailable.
    prev_history: [(date, price)] from the last saved file; prev_meta: {iso date: meta};
    prev_at: when that file was written (aware datetime) or None.
    """
    y = dict(yahoo or [])
    f = dict(ft or [])
    prev = dict(prev_history or [])
    prev_meta = prev_meta or {}
    stamp = now.isoformat(timespec="seconds")

    def prev_is_close(d):
        m = prev_meta.get(d.isoformat())
        if m is not None:
            return bool(m.get("final"))
        # Older files have no notes: judge by when the file was written.
        return prev_at is not None and is_final(kind, d, prev_at)

    ft_published = {d: p for d, p in f.items() if is_final(kind, d, now)}   # FT's row for today is intraday
    start = min(y) if y else (min(prev) if prev else None)
    candidates = set(y) | set(ft_published) | {d for d in prev if prev_is_close(d)}
    dates = sorted(d for d in candidates if start is None or d >= start)

    history, meta, corrections, notes = [], {}, [], []
    for d in dates:
        saved = prev.get(d) if prev_is_close(d) else None
        if d in y:
            price, src, final = y[d], "yahoo", is_final(kind, d, now)
        elif d in ft_published:
            price, src, final = ft_published[d], "ft", True
            notes.append(f"{d}: Yahoo has no price; used FT's published close.")
        elif saved is not None:
            old = prev_meta.get(d.isoformat(), {})
            history.append((d, saved))
            meta[d.isoformat()] = {"src": old.get("src", "yahoo"), "at": old.get("at", prev_at.isoformat(timespec="seconds") if prev_at else None),
                                   "final": True, "kept": True}
            notes.append(f"{d}: Yahoo and FT have no price; kept the close saved at {meta[d.isoformat()]['at']}.")
            continue
        else:
            continue
        if final and saved is not None and abs(price - saved) > (1e-6 if src == "yahoo" else TOLERANCE):
            corrections.append({"date": d.isoformat(), "saved": saved, "published": price, "source": src,
                                "difference": round(price - saved, 6)})
        history.append((d, price))
        meta[d.isoformat()] = {"src": src, "at": stamp, "final": final}

    cutoff = (now.astimezone(LONDON).date() - dt.timedelta(days=META_DAYS)).isoformat()
    meta = {k: v for k, v in meta.items() if k >= cutoff}
    return history, meta, corrections, notes
