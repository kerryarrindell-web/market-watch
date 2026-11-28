import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed"))
import briefing  # noqa: E402

NOW = dt.datetime(2026, 11, 28, 21, 40, tzinfo=dt.timezone.utc)
RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Nvidia shares slide as AI spending doubts grow</title><link>https://example.org/a</link>
  <pubDate>Fri, 27 Nov 2026 14:00:00 GMT</pubDate></item>
<item><title>Bank of England holds interest rates</title><link>https://example.org/b</link>
  <pubDate>Thu, 26 Nov 2026 12:00:00 GMT</pubDate></item>
<item><title>Celebrity bakery opens new branch</title><link>https://example.org/c</link>
  <pubDate>Fri, 27 Nov 2026 09:00:00 GMT</pubDate></item>
<item><title>Undated story about gold</title><link>https://example.org/d</link></item>
<item><title>Old story about oil prices</title><link>https://example.org/e</link>
  <pubDate>Mon, 02 Nov 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_rss_keeps_only_dated_linked_items_verbatim():
    items = briefing.parse_rss(RSS, "BBC News")
    titles = [i["title"] for i in items]
    assert "Undated story about gold" not in titles          # every item must be dated
    assert items[0]["title"] == "Nvidia shares slide as AI spending doubts grow"
    assert items[0]["url"] == "https://example.org/a" and items[0]["source"] == "BBC News"


def test_news_is_recent_relevant_and_grouped():
    news, drivers = briefing.build_news(briefing.parse_rss(RSS, "BBC News"), NOW)
    titles = [n["title"] for n in news]
    assert titles == ["Nvidia shares slide as AI spending doubts grow", "Bank of England holds interest rates"]
    assert {d["topic"] for d in drivers} == {"AI and big tech", "Interest rates and inflation"}


def test_fed_and_boe_calendars():
    today = dt.date(2026, 11, 28)
    fed = briefing.parse_fed("2026 FOMC Meetings January 27-28 ... November 3-4 December 8-9* "
                             "2027 FOMC Meetings January 26-27", today)
    assert [f["date"] for f in fed] == ["2026-12-09"]
    boe = briefing.parse_boe("Thursday 5 November Thursday 17 December Thursday 4 February", today)
    assert [b["date"] for b in boe] == ["2026-12-17"]


def test_failed_sources_keep_previous_sections_and_forecasts(monkeypatch):
    def boom(url):
        raise OSError("down")
    monkeypatch.setattr(briefing, "get", boom)
    prev = {"schema": 2, "updated": "2026-11-27T21:40:00+00:00",
            "sections": {"news": {"items": [{"title": "x"}], "updated": "2026-11-27T21:40:00+00:00"},
                         "drivers": {"topics": [{"topic": "t", "items": []}], "updated": "2026-11-27T21:40:00+00:00"},
                         "coming_up": {"items": [], "updated": "2026-11-27T21:40:00+00:00"}},
            "forecasts": {"items": [{"bank": "Morgan Stanley", "value": 8700}]}}
    out = briefing.build(prev, NOW)
    assert out["status"] == "failed" and out["updated"] == prev["updated"]
    assert out["sections"]["news"]["items"] == [{"title": "x"}] and out["sections"]["news"]["kept_from_previous"]
    assert out["forecasts"] == prev["forecasts"]               # never edited by the job


def test_topic_matching_ignores_off_topic_stories():
    t = briefing.topic_of
    assert t("Christmas market 'absolutely vital' for businesses") is None
    assert t("Amazon's sale deals deceive customers, thinktank alleges") is None
    assert t("'It's not helping': calls for guardrails as AI use rises at US retailers") is None
    assert t("Asia made a big AI bet on Nvidia. What happens now?") == "AI and big tech"
    assert t("The S&P 500 is in a correction. Bear markets and recessions don't always follow") == "Stock markets"
    assert t("Bank of England holds interest rates") == "Interest rates and inflation"
