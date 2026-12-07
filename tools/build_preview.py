"""Bundle public/ into one shareable preview page (no service worker, no install).

Usage: python3 tools/build_preview.py OUT_DIR [SEED.json]
Writes OUT_DIR/index.html (CSS and JS inlined) and copies OUT_DIR/data/*.json.
"""
import re
import shutil
import sys
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "public"
out = Path(sys.argv[1])
(out / "data").mkdir(parents=True, exist_ok=True)

html = (PUBLIC / "index.html").read_text()
body = re.search(r"<body>(.*)</body>", html, re.S).group(1)
body = re.sub(r'<script src="[a-z]+\.js"[^>]*></script>', "", body)
css = (PUBLIC / "styles.css").read_text()
js = (PUBLIC / "app.js").read_text() + "\n" + (PUBLIC / "portfolio.js").read_text() + "\n" + (PUBLIC / "lookthrough.js").read_text()
# Optional private seed (personal figures) for the preview only: never committed.
seed = Path(sys.argv[2]).read_text() if len(sys.argv) > 2 else ""

page = f"""<title>Market watch</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
{css}
</style>
{body}
<script>
document.documentElement.dataset.theme = "dark";
{"window.MW_SEED = " + seed + ";" if seed else ""}
{js}
</script>
"""
(out / "index.html").write_text(page)
for f in ("prices.json", "commentary.json", "holdings.json", "status.json", "t212.enc.json"):
    if (PUBLIC / "data" / f).exists():
        shutil.copy(PUBLIC / "data" / f, out / "data" / f)
print(out / "index.html")
