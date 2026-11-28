"""Build public/data/commentary.json: the weekday market briefing.

Run: python3 feed/briefing.py [--out PATH] [--now ISO]

Nothing is written by hand or generated: every item is a real headline or an
official calendar entry, with its source, date and link.
  * In the news / market drivers: headlines from public RSS feeds (BBC, Guardian,
    CNBC), quoted as published, from the last 7 days, grouped by topic.
  * Coming up: the Federal Reserve's and Bank of England's own meeting calendars.
  * Bank forecasts: kept exactly as stored (dated, linked, labelled as opinions);
    this job never edits them.
If a section can't be refreshed, or finds nothing, its previous version is kept
with its original date, so the app never shows blanks. No personal data is used.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
UA = "Mozilla/5.0 (market-watch personal feed)"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "public" / "data" / "commentary.json"

FEEDS = [
    ("BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("The Guardian", "https://www.theguardian.com/business/rss"),
    ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
]
FED_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BOE_URL = "https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates"

FINANCE = (r"shares?|stocks?|investors?|earnings|valuations?|bubble|spending|chips?|markets?|sell-?off|rally|"
           r"slump|surge|plunge|tumble|slide|\bbet\b|profits?|revenue|record high|correction")
TOPICS = [  # (topic, pattern, also required); a headline goes under the first topic it matches
    ("AI and big tech", r"\bAI\b|artificial intelligence|Nvidia|Apple|Microsoft|Alphabet|Google|Amazon|\bMeta\b|"
     r"chipmakers?|semiconductors?|tech stocks?", FINANCE),
    ("Interest rates and inflation", r"interest rates?|inflation|Federal Reserve|\bthe Fed\b|\bFed\b|Bank of England|"
     r"rate cuts?|rate rise|bond yields?|gilts?|Treasur(y|ies)", None),
    ("Gold and oil", r"\bgold\b|\boil price|\boil\b.*\b(price|barrel|Opec)|Brent|crude", None),
    ("Trade and tariffs", r"tariffs?|trade war|trade deal", None),
    ("Stock markets", r"stock markets?|\bstocks\b|\bshares\b|FTSE|S&P 500|Wall Street|\bDow\b|Nasdaq|"
     r"bear market|bull market|global markets", None),
]
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
WINDOW_DAYS = 7
AHEAD_DAYS = 45


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


# ---------------------------------------------------------------- news

def parse_rss(xml_bytes: bytes, source: str) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    out = []
    for item in root.iter("item"):
        title = html.unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip()
        pub = item.findtext("pubDate")
        if not title or not link.startswith("https://") or not pub:
            continue
        try:
            published = parsedate_to_datetime(pub).astimezone(dt.timezone.utc)
        except (TypeError, ValueError):
            continue  # undated items are left out: every item must be dated
        out.append({"title": title, "source": source, "url": link,
                    "published": published.isoformat(timespec="minutes")})
    return out


def topic_of(title: str) -> str | None:
    for topic, pattern, required in TOPICS:
        if re.search(pattern, title, re.I) and (not required or re.search(required, title, re.I)):
            return topic
    return None


def build_news(items: list[dict], now: dt.datetime) -> tuple[list[dict], list[dict]]:
    since = now - dt.timedelta(days=WINDOW_DAYS)
    seen, recent = set(), []
    for it in sorted(items, key=lambda x: x["published"], reverse=True):
        key = re.sub(r"\W+", " ", it["title"].lower()).strip()
        if key in seen or dt.datetime.fromisoformat(it["published"]) < since:
            continue
        t = topic_of(it["title"])
        if not t:
            continue
        seen.add(key)
        recent.append(dict(it, topic=t))
    news = recent[:6]
    drivers = []
    for topic, _, _ in TOPICS:
        group = [x for x in recent if x["topic"] == topic][:3]
        if group:
            drivers.append({"topic": topic, "items": group})
    return news, drivers


# ---------------------------------------------------------------- calendars

def page_text(raw: bytes) -> str:
    s = raw.decode("utf-8", "replace")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))


def parse_fed(text: str, today: dt.date) -> list[dict]:
    """FOMC meetings: '<Year> FOMC Meetings ... November 3-4 ... December 8-9*'."""
    out = []
    for ym in re.finditer(r"(20\d\d) FOMC Meetings", text):
        year = int(ym.group(1))
        nxt = re.search(r"20\d\d FOMC Meetings", text[ym.end():])
        seg = text[ym.end(): ym.end() + (nxt.start() if nxt else 6000)]
        for m in re.finditer(r"\b(" + "|".join(MONTHS) + r")(?:/(" + "|".join(MONTHS) + r"))? (\d{1,2})-(\d{1,2})\b", seg):
            month = m.group(2) or m.group(1)          # 'April/May 30-1' ends in May
            try:
                day = dt.date(year, MONTHS.index(month) + 1, int(m.group(4)))
            except ValueError:
                continue
            if today <= day <= today + dt.timedelta(days=AHEAD_DAYS):
                out.append({"date": day.isoformat(), "text": "US Federal Reserve interest-rate decision",
                            "source": "Federal Reserve", "url": FED_URL})
    return out


def parse_boe(text: str, today: dt.date) -> list[dict]:
    """MPC announcement dates, e.g. 'Thursday 17 December'; the year is the next one that fits."""
    out = []
    for m in re.finditer(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday) (\d{1,2}) (" + "|".join(MONTHS) + r")\b", text):
        wd, d, mon = m.group(1), int(m.group(2)), MONTHS.index(m.group(3)) + 1
        for year in (today.year, today.year + 1):
            try:
                day = dt.date(year, mon, d)
            except ValueError:
                continue
            if day.strftime("%A") == wd and today <= day <= today + dt.timedelta(days=AHEAD_DAYS):
                out.append({"date": day.isoformat(), "text": "Bank of England interest-rate decision",
                            "source": "Bank of England", "url": BOE_URL})
                break
    return out


# ---------------------------------------------------------------- build

def build(previous: dict, now: dt.datetime) -> dict:
    today = now.astimezone(LONDON).date()
    prev_sections = previous.get("sections", {}) if previous.get("schema") == 2 else {}
    stamp = now.isoformat(timespec="seconds")
    errors, sections, refreshed = [], {}, 0

    items, feeds_ok = [], []
    for source, url in FEEDS:
        try:
            items += parse_rss(get(url), source)
            feeds_ok.append(source)
        except Exception as e:
            errors.append(f"{source} feed: {type(e).__name__}: {e}")
    news, drivers = build_news(items, now) if items else ([], [])

    def keep_or_new(name, fresh, payload):
        nonlocal refreshed
        if fresh:
            sections[name] = dict(payload, updated=stamp)
            refreshed += 1
        elif name in prev_sections:
            sections[name] = dict(prev_sections[name], kept_from_previous=True)
            errors.append(f"{name}: nothing new, kept the version from {prev_sections[name].get('updated')}")
        else:
            sections[name] = dict(payload, updated=stamp)   # first run: an honest empty list

    keep_or_new("news", bool(news), {"items": news, "sources": feeds_ok})
    keep_or_new("drivers", bool(drivers), {"topics": drivers, "sources": feeds_ok})

    cal, cal_ok = [], []
    for name, url, parse in (("Federal Reserve", FED_URL, parse_fed), ("Bank of England", BOE_URL, parse_boe)):
        try:
            cal += parse(page_text(get(url)), today)
            cal_ok.append(name)
        except Exception as e:
            errors.append(f"{name} calendar: {type(e).__name__}: {e}")
    cal = sorted({(c["date"], c["source"]): c for c in cal}.values(), key=lambda c: c["date"])
    # An empty calendar is a real answer only if both calendars were read.
    keep_or_new("coming_up", bool(cal) or len(cal_ok) == 2, {"items": cal, "sources": cal_ok})

    forecasts = previous.get("forecasts") or {}
    status = "ok" if not errors else ("partial" if refreshed else "failed")
    return {
        "schema": 2,
        "updated": stamp if refreshed else previous.get("updated"),
        "last_attempt": stamp,
        "status": status,
        "errors": errors,
        "sections": sections,
        "forecasts": forecasts,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--now", help="ISO time, for testing")
    args = ap.parse_args()
    now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    try:
        previous = json.loads(args.out.read_text())
    except Exception:
        previous = {}
    data = build(previous, now)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    tmp.replace(args.out)
    s = data["sections"]
    print(f"briefing {data['status']}: news {len(s['news']['items'])}, drivers {len(s['drivers']['topics'])} topics, "
          f"coming up {len(s['coming_up']['items'])}")
    for e in data["errors"]:
        print("  -", e)
    return 0 if data["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
