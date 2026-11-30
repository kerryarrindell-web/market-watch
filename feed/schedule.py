"""Decide which updates are due, by the London clock.

Prints GitHub step outputs: prices=, briefing=, holdings= (true/false) and reason=.

Timetable (Europe/London, so it is the same in GMT and BST):
  prices    every 30 min 08:00-17:00 Mon-Fri, 19:00 Mon-Fri, 09:00 Sat
  briefing  19:00 Mon-Fri
  holdings  09:00 Mon-Sat
An update is due when its most recent timetable slot hasn't been attempted yet
(per status.json). So a late trigger still catches up a missed slot, and a
duplicate trigger (GitHub's timer plus the outside timer) does nothing.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
DATA = Path(__file__).resolve().parents[1] / "public" / "data"


def slots(day: dt.date, job: str) -> list[dt.time]:
    wd = day.weekday()  # Mon=0 .. Sun=6
    if job == "prices":
        if wd < 5:
            return [dt.time(h, m) for h in range(8, 17) for m in (0, 30)] + [dt.time(17, 0), dt.time(19, 0)]
        return [dt.time(9, 0)] if wd == 5 else []
    if job == "briefing":
        return [dt.time(19, 0)] if wd < 5 else []
    if job == "holdings":
        return [dt.time(9, 0)] if wd < 6 else []
    raise ValueError(job)


def last_slot(now: dt.datetime, job: str) -> dt.datetime | None:
    local = now.astimezone(LONDON)
    for back in range(0, 8):
        day = local.date() - dt.timedelta(days=back)
        for t in sorted(slots(day, job), reverse=True):
            at = dt.datetime.combine(day, t, LONDON)
            if at <= local:
                return at
    return None


def last_attempt(status: dict, job: str) -> dt.datetime | None:
    ts = status.get(job, {}).get("last_attempt")
    return dt.datetime.fromisoformat(ts) if ts else None


def decide(now: dt.datetime, status: dict, event: str, force: bool) -> dict:
    if event == "push":
        return {"prices": False, "briefing": False, "holdings": False, "reason": "code change: publish only"}
    if force:
        return {"prices": True, "briefing": True, "holdings": True, "reason": "manual run: everything"}
    out, why = {}, []
    for job in ("prices", "briefing", "holdings"):
        slot = last_slot(now, job)
        done = last_attempt(status, job)
        due = slot is not None and (done is None or done < slot)
        out[job] = due
        if due:
            why.append(f"{job} for {slot:%a %H:%M}")
    # Any update means fresh prices too, so the published app is consistent.
    out["prices"] = out["prices"] or out["briefing"] or out["holdings"]
    out["reason"] = ", ".join(why) or "nothing due (already done for the latest slot)"
    return out


def main() -> int:
    try:
        status = json.loads((DATA / "status.json").read_text())
    except Exception:
        status = {}
    result = decide(dt.datetime.now(dt.timezone.utc), status,
                    os.environ.get("EVENT", ""), os.environ.get("FORCE", "").lower() == "true")
    for k, v in result.items():
        print(f"{k}={str(v).lower() if isinstance(v, bool) else v}")
    print(result, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
