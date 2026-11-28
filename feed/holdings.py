"""Fetch official, dated holdings for the funds in the portfolio and write
public/data/holdings.json. Run: python3 feed/holdings.py [--out PATH]

Sources (each fund's own provider only; nothing is estimated):
  * VWRP: Vanguard UK's official product page, which publishes the country
    allocation and the top 10 holdings, each with an "As at" date.
  * SGLN: a physical gold ETC; it holds gold bullion only, so its exposure is
    "Gold" by definition. No holdings file is needed or used.
  * MyMap 8: BlackRock's own file can't be downloaded (its site refuses
    automated downloads, HTTP 403), and that block is not worked around.
    Instead, with the user's agreement, MyMap 8 uses the Financial Times'
    dated fund data (Morningstar): its region breakdown and its top 10 inner
    funds, then each inner fund's own dated top 10. Labelled as FT/Morningstar.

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
import urllib.parse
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

SUFFIXES = re.compile(r",?\s*\b(Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|plc|S\.?A|AG|N\.?V|SE|"
                      r"Class [A-Z]|Cl [A-Z]|and)\.?,?$", re.I)
SHORT = {"NVIDIA": "Nvidia", "Taiwan Semiconductor Manufacturing": "TSMC", "Meta Platforms": "Meta",
         "JPMorgan Chase": "JPMorgan", "JPMorgan Chase &": "JPMorgan", "Micron Technology": "Micron",
         "Advanced Micro Devices": "AMD", "ASML Holding": "ASML", "Eli Lilly": "Eli Lilly", "Samsung Electronics": "Samsung",
         "Amazon.com": "Amazon"}


def clean_name(name: str) -> str:
    """'Alphabet Inc' and 'Alphabet Inc Class C' -> 'Alphabet' (share classes combine)."""
    n = re.sub(r"\s+", " ", name).strip()
    if n.isupper() and len(n) > 5:                       # "TOYOTA MOTOR CORPORATION" -> "Toyota Motor Corporation"
        n = " ".join(w if len(w) <= 3 and w not in ("INC", "LTD", "CO.") else w.capitalize() for w in n.split())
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


FT = "https://markets.ft.com/data"
FT_MYMAP8 = f"{FT}/funds/tearsheet/holdings?s=GB00BN090N06:GBP"
FT_REGION_GROUPS = {"United States": "us", "United Kingdom": "uk", "Japan": "japan",
                    "Latin America": "other", "Developed Asia": "other", "Emerging Asia": "other",
                    "Eurozone": "other", "Europe - ex Euro": "other", "Canada": "other",
                    "Australasia": "other", "Africa": "other", "Middle East": "other",
                    "Europe - Emerging": "other", "Africa/Middle East": "other"}


def ft_date(text: str) -> str | None:
    m = re.search(r"As of ([A-Z][a-z]{2}) (\d{1,2}) (\d{4})", text)
    return dt.datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat() if m else None


def ft_page(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode("utf-8", "replace")
    return raw, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def ft_top10(raw: str, text: str) -> tuple[list[dict], float | None]:
    """Top 10 holdings table: name, FT link (if any) and weight."""
    i = text.find("Top 10 holdings Top 10 holdings as a per cent of portfolio")
    j = text.find("Per cent of portfolio in top 10 holdings", i)
    if i < 0 or j < 0:
        raise ValueError("FT top 10 table not found")
    seg = text[text.find("Long allocation", i) + len("Long allocation"): j]
    rows = re.findall(r"(.+?) (?:([A-Z0-9.]+:[A-Z]+(?::[A-Z]{3})?)|--)? ?(?:[+-][\d.,]+%|--) ([\d.]+)%", seg)
    covered = re.search(r"Per cent of portfolio in top 10 holdings: ([\d.]+)%", text)
    links = dict(re.findall(r'href="/data/(funds|etfs)/tearsheet/summary\?s=([^"]+)"', raw)[::-1] and [])
    kinds = {sym: kind for kind, sym in re.findall(r'href="/data/(funds|etfs)/tearsheet/summary\?s=([^"]+)"', raw)}
    out = [{"name": n.strip(), "symbol": sym or None, "kind": kinds.get(sym), "pct": float(p)} for n, sym, p in rows]
    if not out:
        raise ValueError("no FT top 10 rows parsed")
    return out, float(covered.group(1)) if covered else None


def ft_search(name: str) -> str | None:
    """FT symbol for an inner ETF FT lists without a link (prefers the Acc share class)."""
    q = re.sub(r"\b(ETF|UCITS|USD|GBP|Acc|Dist)\b", "", name).replace("Scrn", "Screened").replace("Enh", "Enhanced")
    url = f"{FT}/searchapi/searchsecurities?query=" + urllib.parse.quote(re.sub(r"\s+", " ", q).strip())
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        found = json.load(r).get("data", {}).get("security", [])
    acc = [x for x in found if "Acc" in (x.get("name") or "")]
    return (acc or found or [{}])[0].get("symbol")


def fetch_mymap8_ft() -> dict:
    raw, text = ft_page(FT_MYMAP8)
    r0 = text.find("Region % Net assets") if "Region % Net assets" in text else text.find("Americas ", text.find("Regions weighting") - 900)
    seg = text[text.rfind("Sector % Net assets Category average", 0, text.find("Regions weighting")):text.find("Regions weighting")]
    regions_raw = {k: float(v) for k, v in re.findall(r"([A-Z][A-Za-z /-]+?) ([\d.]+)% [\d.]+%", seg)}
    regions: dict[str, float] = {}
    for k, v in regions_raw.items():
        g = FT_REGION_GROUPS.get(k.strip())
        if g:
            regions[g] = round(regions.get(g, 0) + v, 4)
    if "us" not in regions:
        raise ValueError("FT region table not parsed")
    itemised = round(sum(regions.values()), 4)
    if itemised < 100:
        regions["not_itemised"] = round(100 - itemised, 4)
    regions_as_of = ft_date(text[text.find("Regions weighting") - 40:])
    inner, inner_cov = ft_top10(raw, text)

    combined: dict[str, dict] = {}
    covered = 0.0
    dates = []
    for f in inner:
        sym = f["symbol"]
        kind = f["kind"]
        try:
            if not sym:
                sym, kind = ft_search(f["name"]), "etfs"
            if not sym:
                raise ValueError("not found on FT")
            fraw, ftext = ft_page(f"{FT}/{kind or 'etfs'}/tearsheet/holdings?s={sym}")
            top, cov = ft_top10(fraw, ftext)
            f.update(status="ok", ft_symbol=sym, holdings_as_of=ft_date(ftext), covered_pct=cov,
                     holdings=[{"name": h["name"], "pct": h["pct"]} for h in top])
            dates.append(f["holdings_as_of"])
            covered += f["pct"] * (cov or sum(h["pct"] for h in top)) / 100
            for h in top:
                key = clean_name(h["name"])
                c = combined.setdefault(key, {"name": key, "pct": 0.0, "lines": []})
                c["pct"] = round(c["pct"] + f["pct"] * h["pct"] / 100, 5)
                c["lines"].append(f"{h['name']} via {f['name']}")
        except Exception as e:
            f.update(status="no_data", reason=f"{type(e).__name__}: {e}")
    dates = [d for d in dates if d]
    return {
        "status": "ok", "provider": "FT (Morningstar data)", "official": False,
        "source_url": FT_MYMAP8,
        "regions": regions, "regions_as_of": regions_as_of,
        "inner_funds": inner, "inner_covered_pct": inner_cov,
        "holdings": sorted(combined.values(), key=lambda x: -x["pct"]),
        "holdings_scope": "top 10 of each inner fund",
        "holdings_covered_pct": round(covered, 4),
        "holdings_as_of": min(dates) if dates else None,
        "holdings_as_of_latest": max(dates) if dates else None,
        "blackrock": None,
    }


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
    blackrock = fetch_blackrock_mymap8()           # recorded so the page can say why FT is used
    try:
        mm = fetch_mymap8_ft()
        mm["blackrock"] = blackrock.get("reason")
    except Exception as e:
        mm = dict(blackrock, reason=f"{blackrock.get('reason', '')} FT data also failed ({type(e).__name__}: {e}).".strip())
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
