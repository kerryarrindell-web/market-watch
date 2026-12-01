import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed"))
import stats  # noqa: E402
from fetch import cross_check  # noqa: E402

D = dt.date


def s(*pairs):
    return [(D(2026, m, d), p) for (m, d), p in pairs]


ETF = s(((11, 2), 100), ((11, 3), 101), ((11, 4), 99), ((11, 25), 110), ((11, 26), 111), ((11, 27), 112))
# Fund priced a day behind, and missing 3 Nov: that gap must stay a gap.
FUND = s(((11, 2), 10), ((11, 4), 10.5), ((11, 25), 11), ((11, 26), 11.2))


def test_latest_move_uses_own_dates():
    mv = stats.latest_move(FUND)
    assert mv["from_date"] == D(2026, 11, 25) and mv["to_date"] == D(2026, 11, 26)
    assert round(mv["pct"], 4) == round((11.2 / 11 - 1) * 100, 4)


def test_common_dates_skip_gaps_rather_than_fill():
    common = stats.common_dates({"etf": ETF, "fund": FUND})
    assert D(2026, 11, 3) not in common and D(2026, 11, 27) not in common
    assert common[-1] == D(2026, 11, 26)


def test_aligned_totals_use_matching_dates():
    t = stats.aligned_totals({"etf": ETF, "fund": FUND})
    assert t["as_of"] == D(2026, 11, 26)
    assert t["today"]["from_date"] == D(2026, 11, 25)
    assert round(t["today"]["pct"]["etf"], 6) == round((111 / 110 - 1) * 100, 6)
    assert t["week"]["from_date"] == D(2026, 11, 4)   # last shared date <= 19 Nov
    assert t["month"] is None   # no shared date a month back: no data, not a guess


def test_missing_market_means_no_totals():
    assert stats.aligned_totals({"etf": ETF, "fund": []}) is None
    assert stats.rebased({"etf": ETF, "fund": []}, 1) is None


def test_rebased_starts_at_zero_and_keeps_gaps():
    r = stats.rebased({"etf": ETF, "fund": FUND}, 1)
    assert r["start_date"] == D(2026, 11, 2)
    for series in r["series"].values():
        assert series[0][1] == 0.0
    fund_dates = [d for d, _ in r["series"]["fund"]]
    assert D(2026, 11, 3) not in fund_dates          # not filled
    assert r["series"]["etf"][-1][0] == D(2026, 11, 27)  # ETF keeps its newer price


def test_minus_months_clamps_month_end():
    assert stats.minus_months(D(2026, 3, 31), 1) == D(2026, 2, 28)
    assert stats.minus_months(D(2026, 1, 15), 3) == D(2025, 10, 15)


def test_business_days_behind():
    fri = D(2026, 11, 27)
    assert stats.business_days_behind(fri, D(2026, 11, 30)) == 0   # Monday
    assert stats.business_days_behind(fri, D(2026, 12, 1)) == 1    # Tuesday
    assert stats.business_days_behind(fri, fri) == 0


def test_weekly_change():
    wk = stats.change_over_days(ETF, 7)
    assert wk["from_date"] == D(2026, 11, 4)


def test_cross_check_tolerates_ft_rounding_only():
    y = s(((11, 25), 3.9066), ((11, 26), 3.9514))
    assert cross_check(y, s(((11, 25), 3.91), ((11, 26), 3.95)))["status"] == "agrees"
    assert cross_check(y, s(((11, 25), 3.91), ((11, 26), 3.97)))["status"] == "disagrees"
    assert cross_check(y, s(((11, 20), 3.9),))["status"] == "no_overlap"


def test_failed_download_keeps_last_real_prices_and_flags_them(tmp_path, monkeypatch):
    import json
    import fetch

    good = {"vwrp": ETF, "vuag": ETF, "sgln": ETF, "hsbc": FUND, "mymap8": FUND}
    sym_to_id = {m["symbol"]: m["id"] for m in fetch.MARKETS}
    def no_ft(code, kind="fund"):
        raise ConnectionError("FT down")
    monkeypatch.setattr(fetch, "fetch_ft", no_ft)
    monkeypatch.setattr(fetch, "fetch_context", lambda: {})
    monkeypatch.setattr(fetch, "fetch_yahoo", lambda sym: (good[sym_to_id[sym]], {"source_currency": "GBP"}))
    out = tmp_path / "prices.json"
    now = dt.datetime(2026, 11, 27, 18, tzinfo=fetch.LONDON)     # after the close: 27 Nov is a real close
    out.write_text(json.dumps(fetch.build(out, now), default=fetch.to_json))

    def broken(sym):
        if sym == "VWRP.L":
            raise ConnectionError("down")
        return good[sym_to_id[sym]], {"source_currency": "GBP"}

    monkeypatch.setattr(fetch, "fetch_yahoo", broken)
    later = dt.datetime(2026, 12, 2, 12, tzinfo=fetch.LONDON)  # Wednesday
    data = fetch.build(out, later)
    vwrp = next(m for m in data["markets"] if m["id"] == "vwrp")
    assert vwrp["carried_over"] and vwrp["price"] == 112 and vwrp["price_date"] == D(2026, 11, 27)
    assert any(w["type"] == "old_price" and w["market"] == "vwrp" for w in data["warnings"])
    assert any(w["type"] == "ft_unavailable" for w in data["warnings"])      # FT down: warn, don't fail


def test_intraday_price_is_never_kept_as_a_close(tmp_path, monkeypatch):
    import json
    import fetch

    good = {"vwrp": ETF, "vuag": ETF, "sgln": ETF, "hsbc": FUND, "mymap8": FUND}
    sym_to_id = {m["symbol"]: m["id"] for m in fetch.MARKETS}

    def no_ft(code, kind="fund"):
        raise ConnectionError("FT down")
    monkeypatch.setattr(fetch, "fetch_ft", no_ft)
    monkeypatch.setattr(fetch, "fetch_context", lambda: {})
    monkeypatch.setattr(fetch, "fetch_yahoo", lambda sym: (good[sym_to_id[sym]], {"source_currency": "GBP"}))
    out = tmp_path / "prices.json"
    noon = dt.datetime(2026, 11, 27, 12, tzinfo=fetch.LONDON)       # 27 Nov's ETF price is intraday here
    out.write_text(json.dumps(fetch.build(out, noon), default=fetch.to_json))
    monkeypatch.setattr(fetch, "fetch_yahoo", lambda sym: (_ for _ in ()).throw(ConnectionError("down")))
    data = fetch.build(out, dt.datetime(2026, 11, 30, 9, tzinfo=fetch.LONDON))
    vwrp = next(m for m in data["markets"] if m["id"] == "vwrp")
    assert vwrp["price_date"] == D(2026, 11, 26)          # 27 Nov intraday dropped, not kept as a close


def test_no_history_at_all_is_no_data(tmp_path, monkeypatch):
    import fetch

    def broken(sym):
        raise ConnectionError("down")

    monkeypatch.setattr(fetch, "fetch_yahoo", broken)
    monkeypatch.setattr(fetch, "fetch_ft", broken)
    monkeypatch.setattr(fetch, "fetch_context", lambda: {})
    data = fetch.build(tmp_path / "none.json", dt.datetime(2026, 11, 27, 12, tzinfo=fetch.LONDON))
    assert all(m["status"] == "no_data" and m["price"] is None for m in data["markets"])
    assert data["totals"] is None and data["header"]["average_move_pct"] is None
