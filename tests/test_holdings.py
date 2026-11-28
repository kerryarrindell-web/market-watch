import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed"))
import holdings  # noqa: E402

PAGE = (
    "Market allocation As at 31 Oct 2026 Country Region Fund Benchmark Variance +/- "
    "United States of America North America 62.83% 62.71% 0.12% Japan Pacific 5.94% 5.93% 0.01% "
    "United Kingdom Europe 3.25% 3.18% 0.07% China Emerging Markets 2.27% 2.53% -0.26% "
    "Download Holdings details As at 30 Sept 2026 Holding name % of market value Sector Region Market value Shares "
    "Apple Inc 4.74363% Technology US US$4,239,627,231.84 12,301,968 "
    "Alphabet Inc 1.58169% Technology US US$1,413,640,583.52 5,051,603 "
    "Alphabet Inc Class C 1.22962% Technology US US$1,098,977,903.04 3,950,032 "
    "Taiwan Semiconductor Manufacturing Co Ltd 1.68471% Technology TW US$1,505,715,353.40 20,710,257 "
    'Download Total allocation ... "totalHoldings":3934,'
)


def test_parse_vanguard_regions_dates_and_share_classes():
    f = holdings.parse_vanguard(PAGE)
    assert f["regions_as_of"] == "2026-10-31" and f["holdings_as_of"] == "2026-09-30"
    assert f["regions"]["us"] == 62.83 and f["regions"]["japan"] == 5.94 and f["regions"]["uk"] == 3.25
    assert f["regions"]["other"] == 2.27
    assert abs(f["regions"]["not_itemised"] - (100 - 74.29)) < 1e-6   # not guessed into a region
    names = {h["name"]: h for h in f["holdings"]}
    assert set(names) == {"Apple", "Alphabet", "TSMC"}
    assert abs(names["Alphabet"]["pct"] - (1.58169 + 1.22962)) < 1e-9 and len(names["Alphabet"]["lines"]) == 2
    assert f["total_holdings"] == 3934 and f["holdings_scope"] == "top 10"


def test_layout_change_raises_instead_of_guessing():
    import pytest
    with pytest.raises(ValueError):
        holdings.parse_vanguard("Some other page")


def test_failed_fetch_keeps_last_saved_copy(monkeypatch):
    def boom(url):
        raise OSError("down")
    monkeypatch.setattr(holdings, "page_text", boom)
    prev = {"funds": {"vwrp": {"status": "ok", "holdings_as_of": "2026-07-31", "regions": {"us": 60}}}}
    out = holdings.build(prev)
    assert out["funds"]["vwrp"]["carried_over"] and out["funds"]["vwrp"]["holdings_as_of"] == "2026-07-31"
    assert out["funds"]["mymap8"]["status"] == "no_data"
    assert out["funds"]["sgln"]["regions"] == {"gold": 100.0}
