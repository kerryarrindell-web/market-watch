"""My portfolio sums (public/portfolio.js), run in Node with made-up holdings."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

PUBLIC = Path(__file__).resolve().parents[1] / "public"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node")

# A fund with no price since 24 Dec, an ETF priced on the 29th, and a £100 buy due on the 28th.
SETUP = """
const $ = () => ({ addEventListener() {} });   // no page here
const dayMs = (s) => Date.parse(s + "T00:00:00Z");
const mk = (kind, h) => ({ status: "ok", kind, history: h, price: h.at(-1)[1], price_date: h.at(-1)[0],
  move: { from_date: h.at(-2)[0], to_date: h.at(-1)[0], from_price: h.at(-2)[1] } });
const fundDays = [["2026-12-22", 1], ["2026-12-23", 1], ["2026-12-24", 2]];
const markets = { fund: mk("fund", fundDays), etf: mk("etf", [["2026-12-22", 10], ["2026-12-23", 10], ["2026-12-24", 10], ["2026-12-29", 11]]) };
const p = { as_of: "2026-12-07", accounts: [
  { id: "monzo", holdings: [{ market: "fund", units: 1000, invested: 900 }], plans: [{ every: "month", day: 28, amount: 100, from: "2026-12-01" }] },
  { id: "t212", synced: "2026-12-29T08:01:00Z", holdings: [{ market: "etf", units: 12, invested: 120 }], plans: [{ every: "week", weekday: 1, amount: 20 }] } ] };
const totals = (day) => {
  const v = p.accounts.map((a) => valueAccount(a, markets, p.as_of, day));
  return { v, now: { day, value: v[0].value + v[1].value, invested: v[0].invested + v[1].invested } };
};
"""


def _node(src):
    r = subprocess.run(["node", "-"], input=src, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    return r.stdout


def run(body):
    src = SETUP + (PUBLIC / "portfolio.js").read_text() + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
    return json.loads(_node(src))


def test_chart_ends_on_the_total_when_a_fund_price_is_late():
    r = run('const t = totals("2026-12-29"); const h = portfolioHistory(p, markets, 1, t.now); return { now: t.now, h };')
    assert r["now"] == {"day": "2026-12-29", "value": 2232, "invested": 1120}
    # On the 24th: 1000 fund units at £2, and the 12 ETF units less the £20 bought at £11 afterwards, at £10.
    assert r["h"]["value"][-2] == ["2026-12-24", pytest.approx(2000 + (12 - 20 / 11) * 10)]
    assert r["h"]["value"][-1] == ["2026-12-29", 2232]
    assert r["h"]["putIn"][-2:] == [["2026-12-24", 1000], ["2026-12-29", 1120]]


def test_no_extra_point_when_nothing_changed_since_the_last_shared_day():
    r = run('const base = portfolioHistory(p, markets, 1);'
            'return portfolioHistory(p, markets, 1, { day: "2026-12-26", value: base.value.at(-1)[1], invested: base.putIn.at(-1)[1] }).value.at(-1)[0];')
    assert r == "2026-12-24"


def test_unknown_total_is_never_plotted():
    r = run('return portfolioHistory(p, markets, 1, { day: "2026-12-29", value: null, invested: 1120 }).value.at(-1)[0];')
    assert r == "2026-12-24"


def test_estimated_buy_does_not_share_in_a_move_before_it_was_bought():
    # 1000 units rose £1; the £100 bought afterwards must not add to that.
    assert run('return totals("2026-12-29").v[0].today;') == 1000


def test_estimated_buy_shares_in_moves_after_it_was_bought():
    # Bought on the 29th at £2 (50 units), then up £1 on the 30th.
    r = run('markets.fund = mk("fund", [...fundDays, ["2026-12-29", 2], ["2026-12-30", 3]]);'
            'return totals("2026-12-30").v[0].today;')
    assert r == 1050
