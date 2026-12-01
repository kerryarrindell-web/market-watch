"""The 1 Dec 2026 case: Yahoo blanked Mon 30 Nov for the ETFs after we had saved it."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed"))
import calendar_uk as cal  # noqa: E402
import closes  # noqa: E402
import fetch  # noqa: E402

L = cal.LONDON
D = dt.date
at = lambda *a: dt.datetime(*a, tzinfo=L)   # noqa: E731

SAVED_MON_EVENING = [(D(2026, 11, 26), 136.80), (D(2026, 11, 27), 138.20), (D(2026, 11, 30), 140.02)]
YAHOO_TUE_MORNING = [(D(2026, 11, 26), 136.80), (D(2026, 11, 27), 138.20)]        # 30 Nov blank
TUE_0801 = at(2026, 12, 1, 8, 1)


def test_yahoo_blanks_a_day_we_already_saved_and_ft_is_down():
    hist, meta, corr, notes = closes.merge("etf", YAHOO_TUE_MORNING, None, SAVED_MON_EVENING, None,
                                           at(2026, 11, 30, 19, 1), TUE_0801)
    assert hist[-1] == (D(2026, 11, 30), 140.02)                 # saved close kept, not lost
    assert meta["2026-11-30"]["kept"] and meta["2026-11-30"]["final"]
    assert not corr and any("kept the close saved" in n for n in notes)


def test_ft_published_close_fills_the_blank_day():
    ft = [(D(2026, 11, 27), 138.20), (D(2026, 11, 30), 140.02), (D(2026, 12, 1), 140.45)]   # 1 Dec is intraday
    hist, meta, corr, _ = closes.merge("etf", YAHOO_TUE_MORNING, ft, [], None, None, TUE_0801)
    assert hist[-1] == (D(2026, 11, 30), 140.02) and meta["2026-11-30"]["src"] == "ft"
    assert D(2026, 12, 1) not in dict(hist)                      # FT's intraday row isn't a close
    assert not corr


def test_published_figure_that_differs_wins_and_is_logged():
    ft = [(D(2026, 11, 30), 140.10)]
    hist, _, corr, _ = closes.merge("etf", YAHOO_TUE_MORNING, ft, SAVED_MON_EVENING, None,
                                    at(2026, 11, 30, 19, 1), TUE_0801)
    assert dict(hist)[D(2026, 11, 30)] == 140.10
    assert corr == [{"date": "2026-11-30", "saved": 140.02, "published": 140.10, "source": "ft", "difference": 0.08}]
    y = YAHOO_TUE_MORNING + [(D(2026, 11, 30), 140.05)]          # Yahoo republishes a different close
    hist, _, corr, _ = closes.merge("etf", y, None, SAVED_MON_EVENING, None, at(2026, 11, 30, 19, 1), TUE_0801)
    assert dict(hist)[D(2026, 11, 30)] == 140.05 and corr[0]["source"] == "yahoo"


def test_intraday_saved_price_is_not_kept_as_the_close():
    hist, _, _, _ = closes.merge("etf", YAHOO_TUE_MORNING, None, SAVED_MON_EVENING, None,
                                 at(2026, 11, 30, 14, 0), TUE_0801)     # saved before the 16:30 close
    assert D(2026, 11, 30) not in dict(hist)                     # a gap ("no data"), never estimated


def test_fund_prices_are_daily_and_final():
    hist, meta, _, _ = closes.merge("fund", [(D(2026, 11, 30), 4.0515)], None, [], None, None, at(2026, 11, 30, 10, 0))
    assert meta["2026-11-30"]["final"] and hist == [(D(2026, 11, 30), 4.0515)]


def test_uk_calendar_2026():
    hols = cal.bank_holidays(2026)
    assert {D(2026, 4, 3), D(2026, 4, 6), D(2026, 5, 4), D(2026, 5, 25), D(2026, 8, 31),
            D(2026, 12, 25), D(2026, 12, 28), D(2026, 1, 1)} == set(hols)
    assert not cal.is_trading_day(D(2026, 12, 28)) and cal.is_trading_day(D(2026, 12, 24))
    assert cal.close_time(D(2026, 12, 24)) == dt.time(12, 30) and cal.close_time(D(2026, 12, 1)) == dt.time(16, 30)
    assert cal.previous_trading_day(D(2026, 12, 29)) == D(2026, 12, 24)
    assert cal.bank_holidays(2027) >= {D(2027, 1, 1), D(2027, 3, 26), D(2027, 3, 29), D(2027, 12, 27), D(2027, 12, 28)}


def test_early_close_counts_as_final_after_1230():
    hist, meta, _, _ = closes.merge("etf", [(D(2026, 12, 24), 141.0)], None, [], None, None, at(2026, 12, 24, 13, 0))
    assert meta["2026-12-24"]["final"]


def test_expected_dates_use_trading_days():
    assert fetch.expected_date("etf", at(2026, 12, 1, 8, 10)) == D(2026, 11, 30)    # before 08:45: yesterday
    assert fetch.expected_date("etf", at(2026, 12, 1, 9, 0)) == D(2026, 12, 1)
    assert fetch.expected_date("fund", at(2026, 12, 1, 9, 0)) == D(2026, 11, 30)
    assert fetch.expected_date("etf", at(2026, 12, 29, 10, 0)) == D(2026, 12, 29)
    assert fetch.expected_date("fund", at(2026, 12, 29, 10, 0)) == D(2026, 12, 24)   # skips 25 & 28 Dec
    assert fetch.expected_date("etf", at(2026, 12, 28, 10, 0)) == D(2026, 12, 24)    # bank holiday
