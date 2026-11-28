"""Temporary check: what do BlackRock/iShares official pages return from this server?
Prints status, page title, holdings-download links and dates. Fetches nothing else."""
import html, re, urllib.request

UA = "Mozilla/5.0 (market-watch personal feed)"
PAGES = [
    "https://www.blackrock.com/uk/individual/products/326256/",
    "https://www.ishares.com/uk/individual/en/products/258441/",
]

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.geturl(), r.read().decode("utf-8", "replace")

for url in PAGES:
    print("=" * 80, "\n", url)
    try:
        status, final, page = get(url)
    except Exception as e:
        print("FAILED:", type(e).__name__, e); continue
    print("status", status, "final", final, "bytes", len(page))
    t = re.search(r"<title>(.*?)</title>", page, re.S)
    print("title:", html.unescape(t.group(1)).strip() if t else None)
    for link in sorted(set(re.findall(r'[^"\'\s]*\.ajax\?[^"\'\s]*', page)))[:15]:
        print("ajax:", html.unescape(link))
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))
    for kw in ["Holdings", "as of", "As of", "ISIN"]:
        for m in list(re.finditer(kw, text))[:2]:
            print(f"[{kw}]", text[max(0, m.start() - 60): m.start() + 260])
