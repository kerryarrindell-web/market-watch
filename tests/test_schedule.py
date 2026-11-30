import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed"))
import schedule  # noqa: E402

L = ZoneInfo("Europe/London")


def at(y, mo, d, h, mi):
    return dt.datetime(y, mo, d, h, mi, tzinfo=L)


def st(**jobs):
    return {k: {"last_attempt": v.isoformat()} for k, v in jobs.items()}


def test_half_hourly_in_market_hours_gmt_and_bst():
    # Monday 09:37 London (GMT): the 09:30 slot is due once.
    s = st(prices=at(2026, 11, 30, 9, 7), briefing=at(2026, 11, 27, 19, 7), holdings=at(2026, 11, 30, 9, 7))
    r = schedule.decide(at(2026, 11, 30, 9, 37), s, "schedule", False)
    assert r["prices"] and not r["briefing"] and not r["holdings"]
    # same in summer time (BST): 14:07 London
    s = st(prices=at(2026, 6, 1, 13, 37), briefing=at(2026, 5, 29, 19, 5), holdings=at(2026, 6, 1, 9, 5))
    assert schedule.decide(at(2026, 6, 1, 14, 7), s, "schedule", False)["prices"]


def test_duplicate_trigger_does_nothing():
    s = st(prices=at(2026, 11, 30, 9, 31), briefing=at(2026, 11, 27, 19, 7), holdings=at(2026, 11, 30, 9, 7))
    r = schedule.decide(at(2026, 11, 30, 9, 37), s, "workflow_dispatch", False)
    assert not (r["prices"] or r["briefing"] or r["holdings"])


def test_outside_hours_nothing_new_after_1900_done():
    s = st(prices=at(2026, 11, 30, 19, 7), briefing=at(2026, 11, 30, 19, 7), holdings=at(2026, 11, 30, 9, 7))
    r = schedule.decide(at(2026, 11, 30, 22, 0), s, "schedule", False)
    assert not r["prices"]


def test_evening_and_morning_fund_checks_and_catch_up():
    s = st(prices=at(2026, 11, 30, 17, 7), briefing=at(2026, 11, 27, 19, 7), holdings=at(2026, 11, 30, 9, 7))
    r = schedule.decide(at(2026, 11, 30, 19, 7), s, "schedule", False)
    assert r["prices"] and r["briefing"] and not r["holdings"]
    # GitHub skipped 19:00; a late trigger at 23:10 still catches up
    assert schedule.decide(at(2026, 11, 30, 23, 10), s, "schedule", False)["briefing"]
    # Saturday 09:00: prices and holdings, no briefing
    s = st(prices=at(2026, 12, 4, 19, 7), briefing=at(2026, 12, 4, 19, 7), holdings=at(2026, 12, 4, 9, 7))
    r = schedule.decide(at(2026, 12, 5, 9, 8), s, "schedule", False)
    assert r["prices"] and r["holdings"] and not r["briefing"]
    # Sunday: nothing
    s = st(prices=at(2026, 12, 5, 9, 8), briefing=at(2026, 12, 4, 19, 7), holdings=at(2026, 12, 5, 9, 8))
    assert not schedule.decide(at(2026, 12, 6, 12, 0), s, "schedule", False)["prices"]


def test_push_publishes_only_and_force_runs_all():
    assert not schedule.decide(at(2026, 11, 30, 10, 0), {}, "push", False)["prices"]
    assert all(schedule.decide(at(2026, 11, 30, 3, 0), {}, "workflow_dispatch", True)[k] for k in ("prices", "briefing", "holdings"))
