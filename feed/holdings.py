"""Fetch official, dated holdings for the funds in the portfolio and write
public/data/holdings.json. Run: python3 feed/holdings.py [--out PATH]

Sources (each fund's own provider only; nothing is estimated):
  * VWRP: Vanguard UK's official product page, which publishes the country
    allocation and the top 10 holdings, each with an "As at" date.
  * SGLN: a physical gold ETC; it holds gold bullion only, so its exposure is
    "Gold" by definition. No holdings file is needed or used.
  * MyMap 8: BlackRock's official holdings file. BlackRock's site refuses
    automated downloads (HTTP 403 from cloud servers), so this is recorded as
    "no data" with the reason. It is not worked around.

If a fetch fails, the last saved data for that fund is kept with its original
dates, so the page can warn when it is old. Weights are fund-level percentages;
the page turns them into pounds with the units saved on the phone.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (market-watch personal feed)"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "public" / "data" / "holdings.json"

VANGUARD_VWRP = "https://www.vanguard.co.uk/professional/product/etf/equity/9679/ftse-all-world-ucits-etf-usd-accumulating"
BLACKROCK_MYMAP8 = "https://www.blackrock.com/uk/individual/products/326256/"

GROUPS = {  # country -> region group shown in the app
    "United States of America": "us", "United States": "us",
    "United Kingdom": "uk", "Japan": "japan",
}

SUFFIXES = re.compile(r",?\s+(Inc|Corp|Corporation|Co|Ltd|Limited|plc|PLC|SA|AG|NV|SE|Class [A-Z]|Cl [A-Z])\.?$")
SHORT = {"NVIDIA": "Nvidia", "Taiwan Semiconductor Manufacturing": "TSMC", "Meta Platforms": "Meta",
         "Amazon.com": "Amazon"}


def clean_name(name: str) -> str:
    """'Alphabet Inc' and 'Alphabet Inc Class C' -> 'Alphabet' (share classes combine)."""
    n = re.sub(r"\s+", " ", name).strip()
    prev = None
    while prev != n:
        prev, n = n, SUFFIXES.sub("", n).strip()
    return SHORT.get(n, n)


def page_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode("utf-8", "replace")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def parse_date(s: str) -> str:
    return dt.datetime.strptime(s.replace("Sept", "Sep"), "%d %b %Y").date().isoformat()


def parse_vanguard(text: str) -> dict:
    i = text.find("Market allocation As at")
    j = text.find("Holdings details As at", i)
    if i < 0 or j < 0:
        raise ValueError("Vanguard page layout changed: allocation or holdings table not found")
    alloc_seg = text[i:j]
    alloc_date = parse_date(re.match(r"Market allocation As at (\d{1,2} \w+ \d{4})", alloc_seg).group(1))
    countries = [
        {"country": c.strip(), "pct": float(f)}
        for c, _region, f, _b, _v in re.findall(
            r"([A-Z][A-Za-z .,'&()-]*?) (North America|Pacific|Emerging Markets|Europe|Middle East|Other) "
            r"(-?[\d.]+)% (-?[\d.]+)% (-?[\d.]+)%", alloc_seg)
    ]
    if not countries:
        raise ValueError("no country rows parsed")

    h_seg = text[j: text.find("Download", j + 30)]
    h_date = parse_date(re.match(r"Holdings details As at (\d{1,2} \w+ \d{4})", h_seg).group(1))
    head = h_seg.find("Market value Shares ")
    if head < 0:
        raise ValueError("Vanguard holdings table header not found")
    rows = re.findall(r"([A-Z][\w.,&'()\- ]*?) ([\d.]+)% ([A-Z][A-Za-z &]+?) ([A-Z]{2}) US\$[\d,.]+ [\d,]+",
                      h_seg[head + len("Market value Shares "):])
    if not rows:
        raise ValueError("no holdings rows parsed")
    total = re.search(r'"totalHoldings":(\d+)', text)

    regions: dict[str, float] = {}
    for c in countries:
        g = GROUPS.get(c["country"], "other")
        regions[g] = round(regions.get(g, 0) + c["pct"], 4)
    itemised = round(sum(c["pct"] for c in countries), 4)
    if itemised < 100:
        regions["not_itemised"] = round(100 - itemised, 4)

    holdings: dict[str, dict] = {}
    for name, pct, _sector, country, in rows:
        key = clean_name(name)
        h = holdings.setdefault(key, {"name": key, "pct": 0.0, "lines": []})
        h["pct"] = round(h["pct"] + float(pct), 5)
        h["lines"].append(name.strip())
    covered = round(sum(float(r[1]) for r in rows), 4)
    return {
        "status": "ok",
        "provider": "Vanguard",
        "source_url": VANGUARD_VWRP,
        "regions": regions,
        "regions_as_of": alloc_date,
        "countries": countries,
        "holdings": sorted(holdings.values(), key=lambda x: -x["pct"]),
        "holdings_as_of": h_date,
        "holdings_scope": "top 10",
        "holdings_covered_pct": covered,
        "total_holdings": int(total.group(1)) if total else None,
    }


def fetch_blackrock_mymap8() -> dict:
    try:
        page_text(BLACKROCK_MYMAP8)
    except urllib.error.HTTPError as e:
        return {"status": "no_data", "provider": "BlackRock", "source_url": BLACKROCK_MYMAP8,
                "reason": f"BlackRock's website refused the download (HTTP {e.code})."}
    except Exception as e:
        return {"status": "no_data", "provider": "BlackRock", "source_url": BLACKROCK_MYMAP8,
                "reason": f"BlackRock's website could not be reached ({type(e).__name__})."}
    # Reachable, but no parser has been verified against BlackRock's file yet.
    return {"status": "no_data", "provider": "BlackRock", "source_url": BLACKROCK_MYMAP8,
            "reason": "BlackRock's page loaded, but its holdings file has not been checked yet."}


def build(previous: dict) -> dict:
    funds = {}
    try:
        funds["vwrp"] = parse_vanguard(page_text(VANGUARD_VWRP))
    except Exception as e:
        prev = previous.get("funds", {}).get("vwrp")
        funds["vwrp"] = dict(prev, carried_over=True, error=f"{type(e).__name__}: {e}") if prev and prev.get("status") == "ok" \
            else {"status": "no_data", "provider": "Vanguard", "source_url": VANGUARD_VWRP, "reason": f"{type(e).__name__}: {e}"}
    funds["sgln"] = {
        "status": "ok", "provider": "iShares", "by_definition": True,
        "note": "Physical gold ETC: backed by gold bullion only.",
        "regions": {"gold": 100.0}, "holdings": [], "holdings_scope": "gold only",
    }
    prev = previous.get("funds", {}).get("mymap8")
    mm = fetch_blackrock_mymap8()
    funds["mymap8"] = dict(prev, carried_over=True) if mm["status"] != "ok" and prev and prev.get("status") == "ok" else mm
    return {"schema": 1, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "funds": funds}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    try:
        previous = json.loads(args.out.read_text())
    except Exception:
        previous = {}
    data = build(previous)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(args.out)
    for fid, f in data["funds"].items():
        print(f"{fid:7} {f['status']:8} {f.get('holdings_as_of') or f.get('regions_as_of') or ''} {f.get('reason', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
