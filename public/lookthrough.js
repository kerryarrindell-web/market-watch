"use strict";
/* Where my money is: looks through every fund in My portfolio using each provider's
   official, dated holdings (data/holdings.json, written by feed/holdings.py).
   Pounds = the fund's value from My portfolio x the official weight. A fund with no
   official data shows as "no data"; nothing is estimated or filled in. */

const LT_OLD_DAYS = 92;                       // "over 3 months old"
const ltState = { sel: null };
const LT_REGIONS = {
  us: { label: "United States", colour: "var(--ac)" },
  other: { label: "Europe, emerging, other", colour: "var(--s-mymap8)" },
  japan: { label: "Japan", colour: "var(--s-vuag)" },
  uk: { label: "United Kingdom", colour: "var(--s-vwrp)" },
  cash: { label: "Cash", colour: "var(--mu)" },
  gold: { label: "Gold", colour: "color-mix(in srgb, var(--ac) 50%, var(--page))" },
  not_itemised: { label: "Not itemised by the fund", colour: "color-mix(in srgb, var(--mu) 45%, var(--page))" },
  no_data: { label: "No data", colour: "var(--grid)" },
};
const fundName = (id) => state.data?.markets.find((m) => m.id === id)?.short || id;
const ageDays = (iso) => (dayMs(londonToday()) - dayMs(iso)) / 864e5;

function lookThrough(fundValues, total) {
  const funds = state.holdings?.funds || {};
  const regions = {}, holdings = {}, notes = [], missing = [];
  for (const [id, value] of Object.entries(fundValues)) {
    if (value == null) continue;
    const f = funds[id];
    if (!f || f.status !== "ok") {
      regions.no_data = (regions.no_data || 0) + value;
      missing.push({ id, value, reason: f?.reason || "No official holdings file loaded." });
      continue;
    }
    for (const [r, pct] of Object.entries(f.regions || {})) regions[r] = (regions[r] || 0) + (value * pct) / 100;
    for (const h of f.holdings || []) {
      const row = holdings[h.name] || (holdings[h.name] = { name: h.name, gbp: 0, by: {} });
      const gbpAmt = (value * h.pct) / 100;
      row.gbp += gbpAmt; row.by[id] = (row.by[id] || 0) + gbpAmt;
    }
    notes.push({ id, f });
  }
  const segs = Object.entries(regions).filter(([, v]) => v > 0.005)
    .map(([k, v]) => ({ key: k, gbp: v, pct: (v / total) * 100, ...(LT_REGIONS[k] || { label: k, colour: "var(--mu)" }) }))
    .sort((a, b) => (a.key === "no_data") - (b.key === "no_data") || b.gbp - a.gbp);
  const top = Object.values(holdings).sort((a, b) => b.gbp - a.gbp).slice(0, 10);
  return { segs, top, notes, missing, covered: total - (regions.no_data || 0) };
}

function ringSVG(segs, sel) {
  const R = 70, C = 2 * Math.PI * R, gap = segs.length > 1 ? 2 : 0;
  let offset = 0, s = "";
  for (const g of segs) {
    const len = Math.max(0, (g.pct / 100) * C - gap);
    const on = !sel || sel === g.key;
    s += `<circle r="${R}" cx="90" cy="90" fill="none" stroke-width="${sel === g.key ? 24 : 18}"
      style="stroke:${g.colour};opacity:${on ? 1 : 0.35}" stroke-dasharray="${len.toFixed(2)} ${(C - len).toFixed(2)}"
      stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 90 90)"/>`;
    offset += (g.pct / 100) * C;
  }
  return `<svg viewBox="0 0 180 180" class="lt-ring" role="img" aria-label="Allocation by region">${s}</svg>`;
}

function renderLookThrough(fundValues, total) {
  const box = $("lookthrough");
  if (!box) return;
  if (!state.holdings || total == null || !total) { box.hidden = true; return; }
  box.hidden = false;
  const lt = lookThrough(fundValues, total);
  const named = lt.segs.filter((g) => g.key !== "no_data");
  if (ltState.sel && !lt.segs.some((g) => g.key === ltState.sel)) ltState.sel = null;
  const focus = lt.segs.find((g) => g.key === ltState.sel) || named[0] || lt.segs[0];

  // Sources, dates and coverage.
  const dated = lt.notes.map(({ id, f }) => {
    if (f.by_definition) return `${esc(fundName(id))}: gold only (physical gold ETC)`;
    const long = (x) => fmtDay(x, { day: "numeric", month: "short", year: "numeric" });
    const kept = f.carried_over ? " (last saved copy)" : "";
    if (f.official === false) {
      const range = f.holdings_as_of && f.holdings_as_of_latest && f.holdings_as_of !== f.holdings_as_of_latest
        ? `${fmtDay(f.holdings_as_of)}–${long(f.holdings_as_of_latest)}` : long(f.holdings_as_of);
      return `${esc(fundName(id))}: ${esc(f.provider)}, not BlackRock's own file; regions as at ${esc(long(f.regions_as_of))}, inner funds' holdings as at ${esc(range)}${kept}`;
    }
    return `${esc(fundName(id))}: ${esc(f.provider)} (official), as at ${esc(long(f.holdings_as_of || f.regions_as_of))}${kept}`;
  });
  const old = lt.notes.filter(({ f }) => !f.by_definition && ageDays(f.holdings_as_of || f.regions_as_of) > LT_OLD_DAYS);
  const coveredPct = (lt.covered / total) * 100;
  const partial = lt.missing.length > 0 || lt.notes.some(({ f }) => !f.by_definition && f.holdings_scope !== "full");
  const unofficial = lt.notes.some(({ f }) => f.official === false);
  $("lt-sub").innerHTML = `${unofficial ? "Official files where available, FT (Morningstar) for MyMap 8" : "Official holdings files"} · ${partial ? "partial" : "full"} coverage`;
  const warnings = [
    ...old.map(({ id, f }) => `⚠ ${esc(fundName(id))}'s holdings are from ${esc(fmtDay(f.holdings_as_of || f.regions_as_of, { day: "numeric", month: "short", year: "numeric" }))}, over 3 months old.`),
    ...lt.missing.map((x) => `${esc(fundName(x.id))} (${gbp(x.value)}): no data. ${esc(x.reason)}`),
  ];

  $("lt-alloc").innerHTML = `
    <div class="lt-ring-wrap">${ringSVG(lt.segs, ltState.sel)}
      <div class="lt-centre"><span class="lt-pct">${focus ? num(focus.pct, 1) + "%" : "–"}</span><span class="m">${esc(focus?.label || "")}</span></div></div>
    <div class="lt-legend" role="group" aria-label="Regions">${lt.segs.map((g) => `
      <button type="button" class="lt-row" data-reg="${esc(g.key)}" aria-pressed="${ltState.sel === g.key}">
        <i style="background:${g.colour}"></i><span>${esc(g.key === "no_data" ? `No data (${lt.missing.map((x) => fundName(x.id)).join(", ")})` : g.label)}</span>
        <span class="num">${num(g.pct, 1)}%</span></button>`).join("")}</div>
    <p class="m">Covers ${num(coveredPct, 1)}% of your money. ${dated.join(" · ")}.</p>
    ${warnings.map((w) => `<p class="est">${w}</p>`).join("")}`;
  $("lt-alloc").querySelectorAll("[data-reg]").forEach((b) => b.addEventListener("click", () => {
    ltState.sel = ltState.sel === b.dataset.reg ? null : b.dataset.reg;
    renderLookThrough(fundValues, total);
  }));

  // Top holdings across all funds.
  const scopes = lt.notes.filter(({ f }) => !f.by_definition).map(({ id, f }) =>
    `${esc(fundName(id))}: ${esc(f.holdings_scope)}${f.total_holdings ? ` of ${num(f.total_holdings, 0)} holdings` : ""} (${num(f.holdings_covered_pct, 1)}% of the fund)`);
  $("lt-top-sub").textContent = partial ? "Partial coverage · minimum found" : "Full coverage";
  const holdFunds = lt.notes.filter(({ f }) => !f.by_definition);
  $("lt-top").innerHTML = lt.top.length ? `<ol class="lt-top">${lt.top.map((h, i) => {
    const via = [
      ...holdFunds.map(({ id, f }) => (h.by[id] != null ? `${esc(fundName(id))} ${gbp(h.by[id])}` : `${esc(fundName(id))} not in ${f.official === false ? "its inner funds' top 10s" : "its " + esc(f.holdings_scope)}`)),
      ...lt.missing.map((x) => `${esc(fundName(x.id))} no data`),
    ];
    return `<li><div class="lt-line"><span>${i + 1}. ${esc(h.name)}</span><span class="num">${gbp(h.gbp)} · ${num((h.gbp / total) * 100, 1)}%</span></div>
      <div class="m">via ${via.join(" · ")}</div></li>`;
  }).join("")}</ol><p class="m">${scopes.join(" · ")}. Share classes are combined (e.g. Alphabet A and C). % is of your whole portfolio.</p>`
    : '<p class="nd">No data: none of your funds has an official holdings list loaded.</p>';
}
