"use strict";
/* My portfolio: the user's own accounts, valued with the feed's prices.

   Privacy: holdings are saved only in this browser (localStorage). Nothing here is
   sent anywhere, and no personal figures live in the repo. A "setup code" (the same
   data as base64 text) moves them onto a phone in one paste.

   Value = units x the feed's latest real price. Units and amounts invested come
   from the user's apps. Scheduled buys due since the last update are added as
   ESTIMATES (the user asked for this): each buy's amount, split by target weight,
   bought at the feed's real price on that day (or the latest real price if that
   day's price isn't out yet). They are labelled as estimated until the user
   enters real units, which replaces them. */

const PF_KEY = "mw-portfolio";
const pfState = { open: null, editing: false, msg: "", range: "1M", rolled: false };

const gbp = (v) => (v == null || !isFinite(v) ? '<span class="nd">no data</span>' : "£" + num(v, 2));
const gbpSigned = (v) => (v == null || !isFinite(v) ? '<span class="nd">no data</span>'
  : `<span class="${cls(v)}">${v > 0 ? "▲ +" : v < 0 ? "▼ −" : ""}£${num(Math.abs(v), 2)}</span>`);
const units = (v) => (v == null ? "–" : v.toLocaleString("en-GB", { maximumFractionDigits: 4 }));

function loadPortfolio() {
  try {
    const raw = localStorage.getItem(PF_KEY);
    if (raw) return JSON.parse(raw);
  } catch (e) { /* storage blocked or bad JSON */ }
  return window.MW_SEED || null;           // only the private preview build sets this
}
function savePortfolio(p) {
  try { localStorage.setItem(PF_KEY, JSON.stringify(p)); return true; } catch (e) { return false; }
}
const encodeCode = (p) => btoa(unescape(encodeURIComponent(JSON.stringify(p))));
const decodeCode = (s) => JSON.parse(decodeURIComponent(escape(atob(s.trim()))));

/* ---------- dates for plans ---------- */
const addDays = (s, n) => new Date(dayMs(s) + n * 864e5).toISOString().slice(0, 10);
const monthLabel = (s) => fmtDay(s, { month: "short", year: "numeric" });

function planActive(plan, day) {
  return (!plan.from || plan.from <= day) && (!plan.until || plan.until >= day);
}
function nextDate(plan, today) {
  let d = plan.from && plan.from > today ? plan.from : today;
  if (plan.every === "week") {
    for (let i = 0; i < 8; i++, d = addDays(d, 1)) if (new Date(dayMs(d)).getUTCDay() === plan.weekday && planActive(plan, d)) return d;
    return null;
  }
  if (plan.every === "month" && plan.day) {
    for (let i = 0; i < 400; i++, d = addDays(d, 1)) if (Number(d.slice(8)) === plan.day && planActive(plan, d)) return d;
  }
  return null;
}
/* Scheduled buys due after the last update, up to today. Only for plans with a known day. */
function dueSince(plan, since, today) {
  const out = [];
  for (let d = addDays(since, 1); d <= today; d = addDays(d, 1)) {
    if (!planActive(plan, d)) continue;
    const wd = new Date(dayMs(d)).getUTCDay();
    if ((plan.every === "week" && wd === plan.weekday) || (plan.every === "month" && plan.day && Number(d.slice(8)) === plan.day)) out.push(d);
  }
  return out;
}
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
function planText(p) {
  const when = p.every === "week" ? `every ${WEEKDAYS[p.weekday]}` : p.day ? `a month, on the ${p.day}${["th", "st", "nd", "rd"][(p.day % 10 > 3 || [11, 12, 13].includes(p.day)) ? 0 : p.day % 10]}` : "a month";
  const range = p.until ? ` until ${monthLabel(p.until)}` : p.from ? ` from ${monthLabel(p.from)}` : "";
  return `£${num(p.amount, p.amount % 1 ? 2 : 0)} ${when}${range}`;
}
const monthlyEquivalent = (p) => (p.every === "week" ? (p.amount * 52) / 12 : p.amount);

/* ---------- valuation ---------- */
/* First real price on or after the buy date; if none yet, the latest real price. */
function buyPrice(m, day) {
  const h = m?.history || [];
  const hit = h.find((p) => p[0] >= day) || h.at(-1);
  return hit ? { date: hit[0], price: hit[1], pending: hit[0] < day } : null;
}

function estimatedBuys(acc, markets, asOf, today) {
  const weights = acc.holdings.map((h) => (h.target != null ? h.target / 100 : 1 / acc.holdings.length));
  const buys = [];
  for (const pl of acc.plans) {
    for (const d of dueSince(pl, asOf, today)) {
      const parts = acc.holdings.map((h, i) => {
        const bp = buyPrice(markets[h.market], d);
        const amount = pl.amount * weights[i];
        return { market: h.market, amount, units: bp ? amount / bp.price : null, price: bp };
      });
      buys.push({ date: d, amount: pl.amount, parts });
    }
  }
  return buys.sort((a, b) => (a.date < b.date ? -1 : 1));
}

function valueAccount(acc, markets, asOf, today) {
  const buys = estimatedBuys(acc, markets, asOf, today);
  const rows = acc.holdings.map((h) => {
    const m = markets[h.market];
    const extra = buys.flatMap((b) => b.parts.filter((p) => p.market === h.market));
    const estUnits = extra.reduce((t, p) => t + (p.units ?? 0), 0);
    const estPaid = extra.reduce((t, p) => t + p.amount, 0);
    const canEstimate = extra.every((p) => p.units != null);
    const u = h.units != null && canEstimate ? h.units + estUnits : null;
    const ok = m && m.status === "ok" && u != null;
    const value = ok ? u * m.price : null;
    const todayMove = ok && m.move ? u * (m.price - m.move.from_price) : null;
    const invested = h.invested != null ? h.invested + estPaid : null;
    return { h, m, units: u, estUnits, estPaid, value, today: todayMove, invested, gain: value != null && invested != null ? value - invested : null };
  });
  const complete = rows.every((r) => r.value != null);
  const sum = (k) => (complete ? rows.reduce((t, r) => t + (r[k] ?? 0), 0) : null);
  const value = sum("value"), invested = rows.reduce((t, r) => t + (r.invested ?? 0), 0);
  return { rows, buys, value, invested, gain: value != null ? value - invested : null, today: complete ? sum("today") : null };
}
const pctOf = (gain, base) => (gain != null && base ? (gain / base) * 100 : null);

/* ---------- value over time ----------
   Your units are only known on the day you last updated (as_of). Earlier dates
   are worked back from your plans: each scheduled buy between that date and
   as_of is taken off, at the real price on its day. Later dates add the
   estimated buys. Only dates where every fund you hold has a real price are
   plotted. */
function portfolioHistory(p, markets, months) {
  const held = [...new Set(p.accounts.flatMap((a) => a.holdings.map((h) => h.market)))];
  if (!held.every((id) => markets[id]?.history?.length)) return null;
  const sets = held.map((id) => new Set(markets[id].history.map((x) => x[0])));
  const common = [...sets[0]].filter((d) => sets.every((st) => st.has(d))).sort();
  if (common.length < 2) return null;
  const last = common.at(-1), [y, m, d] = last.split("-").map(Number);
  const start = new Date(Date.UTC(y, m - 1 - months, Math.min(d, 28))).toISOString().slice(0, 10);
  const dates = common.filter((x) => x >= start);
  const price = Object.fromEntries(held.map((id) => [id, new Map(markets[id].history)]));
  const events = [];   // {date, sign, account, holding index, units, amount}
  for (const a of p.accounts) {
    const weights = a.holdings.map((h) => (h.target != null ? h.target / 100 : 1 / a.holdings.length));
    for (const pl of a.plans) {
      const past = dueSince(pl, addDays(start, -1), p.as_of);
      const future = dueSince(pl, p.as_of, last);
      for (const [list, after] of [[past, false], [future, true]]) {
        for (const day of list) {
          a.holdings.forEach((h, i) => {
            const bp = buyPrice(markets[h.market], day);
            if (bp) events.push({ date: day, after, h, units: (pl.amount * weights[i]) / bp.price, amount: pl.amount * weights[i] });
          });
        }
      }
    }
  }
  const value = [], putIn = [];
  for (const day of dates) {
    let v = 0, inv = 0, ok = true;
    for (const a of p.accounts) {
      for (const h of a.holdings) {
        let u = h.units, cash = h.invested ?? 0;
        for (const e of events) {
          if (e.h !== h) continue;
          if (!e.after && e.date > day) { u -= e.units; cash -= e.amount; }   // bought after this day
          if (e.after && e.date <= day) { u += e.units; cash += e.amount; }   // estimated buy already made
        }
        if (u == null || u < -1e-9 || cash < 0) ok = false;
        v += Math.max(u, 0) * price[h.market].get(day); inv += cash;
      }
    }
    if (ok) { value.push([day, v]); putIn.push([day, inv]); }
  }
  return value.length > 1 ? { value, putIn, start: dates[0], last, worked: events.some((e) => !e.after) } : null;
}

/* "Today" only for price moves that end today; otherwise the change is labelled
   with the day it is to. Never mixes in or estimates a missing day's move. */
function changeLine(rows, today) {
  const withMove = rows.filter((r) => r.today != null && r.m?.move);
  const sum = (list) => list.reduce((t, r) => t + r.today, 0);
  const todays = withMove.filter((r) => r.m.move.to_date === today);
  if (todays.length) {
    return { value: sum(todays), label: todays.length === rows.length ? "Today" : `Today (${todays.length} of ${rows.length} priced today)` };
  }
  if (!withMove.length) return { value: null, label: "Latest change" };
  const dates = [...new Set(withMove.map((r) => r.m.move.to_date))].sort();
  return { value: sum(withMove), label: `Latest change (to ${dates.map(shortDay).join(" / ")})` };
}

/* ---------- render ---------- */
function renderPortfolio(d) {
  const host = $("pf-body"), p = loadPortfolio();
  if ($("lookthrough")) $("lookthrough").hidden = true;   // shown again below when there is a portfolio
  $("pf-edit").hidden = !p || pfState.editing;
  if (pfState.editing) { renderEditor(p); return; }
  $("pf-editor").hidden = true;
  if (!p) {
    host.innerHTML = `<div class="card"><p>Add your Monzo and Trading 212 holdings to see what they're worth with today's prices.</p>
      <p class="m">Saved only on this phone. Nothing is sent anywhere.</p>
      <button class="chip" type="button" id="pf-setup">Set up</button></div>`;
    $("pf-setup").addEventListener("click", () => { pfState.editing = true; renderPortfolio(state.data); });
    return;
  }
  const markets = Object.fromEntries((d?.markets || []).map((m) => [m.id, m]));
  const today = londonToday();
  const vals = p.accounts.map((a) => valueAccount(a, markets, p.as_of, today));
  const total = vals.every((v) => v.value != null) ? vals.reduce((t, v) => t + v.value, 0) : null;
  const invested = vals.reduce((t, v) => t + v.invested, 0);
  const gain = total != null ? total - invested : null;
  const change = changeLine(vals.flatMap((v) => v.rows), today);
  const allBuys = vals.flatMap((v) => v.buys), estTotal = allBuys.reduce((t, b) => t + b.amount, 0);
  // The plan that applies from the start of next month (so a change already booked shows).
  const [ty, tm] = today.split("-").map(Number);
  const nextMonth = new Date(Date.UTC(ty, tm, 1)).toISOString().slice(0, 10);
  const monthly = p.accounts.map((a) => ({ a, plan: a.plans.find((pl) => planActive(pl, nextMonth)) || a.plans.find((pl) => planActive(pl, today)) }));
  const perMonth = monthly.reduce((t, x) => t + (x.plan ? monthlyEquivalent(x.plan) : 0), 0);
  const changeAhead = p.accounts.some((a) => a.plans.some((pl) => pl.from && pl.from > today && pl.from <= nextMonth));
  const planLead = changeAhead ? `From ${fmtDay(nextMonth, { month: "long" })} you plan` : "You plan";

  let s = `<div class="card pf-total">
    <div class="m">Total value</div>
    <div class="pf-big">${gbp(total)}</div>
    <div class="pf-line">${gbpSigned(gain)} <span class="m">(${pctOf(gain, invested) == null ? "no data" : signed(pctOf(gain, invested))}) on ${gbp(invested)} put in</span></div>
    <div class="pf-line"><span class="m">${esc(change.label)}</span> ${gbpSigned(change.value)}</div>
    ${allBuys.length ? `<p class="est">Includes ${allBuys.length} estimated scheduled ${allBuys.length === 1 ? "buy" : "buys"} (£${num(estTotal, 2)}) since ${esc(fmtDay(p.as_of))}, at the feed's price for each day. Tap Update and enter units from your apps to make it exact.</p>` : ""}
    <div class="seg" role="group" aria-label="Portfolio chart period">
      ${["1M", "3M"].map((r) => `<button class="chip" type="button" data-pfr="${r}" aria-pressed="${r === pfState.range}">${r === "1M" ? "1 month" : "3 months"}</button>`).join("")}
    </div>
    <div class="legend"><span style="color:var(--ac)"><i></i>Value</span><span style="color:var(--mu)"><i class="dash"></i>Put in</span></div>
    <div class="m readout" id="pf-read" aria-live="polite">Slide across the chart to read each day.</div>
    <div class="tchart" id="pf-chart"></div>
    <p class="m" id="pf-chart-note"></p>
    <p class="m">${esc(planLead)} to put in about £${num(perMonth, 0)} a month (${monthly.filter((x) => x.plan).map((x) => `${esc(x.a.name)} ${esc(planText(x.plan))}`).join("; ")}).</p>
  </div><div class="grid pf-grid">`;

  p.accounts.forEach((a, i) => {
    const v = vals[i], open = pfState.open === a.id;
    s += `<article class="tile${open ? " open" : ""}"><button class="tile-head" type="button" data-acc="${esc(a.id)}" aria-expanded="${open}">
      <span class="name">${esc(a.name)}</span><span class="sub">${esc(a.label)}</span>
      <span class="p">${gbp(v.value)}</span>
      <span class="sub">${gbpSigned(v.gain)} (${pctOf(v.gain, v.invested) == null ? "no data" : signed(pctOf(v.gain, v.invested))})</span>
      <span class="sub">${(() => { const c = changeLine(v.rows, today); return `${esc(c.label)} ${gbpSigned(c.value)}`; })()}</span>${v.buys.length ? `<span class="est">Incl. ${v.buys.length} estimated ${v.buys.length === 1 ? "buy" : "buys"}</span>` : ""}</button>
      ${open ? `<div class="more">${accountDetail(a, v, p, today)}</div>` : ""}</article>`;
  });
  s += `</div><p class="m">Values are your units × the latest prices above. Saved only on this phone. Last updated from your apps on ${esc(fmtDay(p.as_of, { day: "numeric", month: "short", year: "numeric" }))}.${pfState.msg ? " " + esc(pfState.msg) : ""}</p>`;
  host.innerHTML = s;
  drawPortfolioChart(p, markets);
  if (typeof renderLookThrough === "function") {
    const fundValues = {};
    vals.forEach((v) => v.rows.forEach((r) => {
      fundValues[r.h.market] = r.value == null ? null : (fundValues[r.h.market] ?? 0) + r.value;
    }));
    renderLookThrough(fundValues, total);
  }
  host.querySelectorAll("[data-pfr]").forEach((b) => b.addEventListener("click", () => {
    pfState.range = b.dataset.pfr;
    host.querySelectorAll("[data-pfr]").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.pfr === pfState.range)));
    drawPortfolioChart(p, markets);
  }));
  // Rolling total: count up once when the app opens.
  const big = host.querySelector(".pf-big");
  if (!pfState.rolled && total != null && big) {
    pfState.rolled = true;
    if (!reduced()) {
      const t0 = performance.now();
      const step = (t) => {
        const k = Math.min(1, (t - t0) / 1100), v = total * (1 - (1 - k) ** 3);
        big.textContent = "£" + num(v, 2);
        if (k < 1) requestAnimationFrame(step);
      };
      big.textContent = "£" + num(0, 2);
      // start when the opening animation has cleared, so it is seen
      setTimeout(() => requestAnimationFrame(step), document.body.classList.contains("splashing") ? 1500 : 0);
    }
  }
  host.querySelectorAll("[data-acc]").forEach((b) => b.addEventListener("click", () => {
    pfState.open = pfState.open === b.dataset.acc ? null : b.dataset.acc; renderPortfolio(state.data);
  }));
}

function drawPortfolioChart(p, markets) {
  const hist = portfolioHistory(p, markets, pfState.range === "3M" ? 3 : 1);
  const box = $("pf-chart"), note = $("pf-chart-note");
  if (!box) return;
  if (!hist) { box.innerHTML = '<p class="nd">No data for this period.</p>'; note.textContent = ""; return; }
  const inv = new Map(hist.putIn);
  drawChart(box, {
    lines: [
      { id: "putin", pts: hist.putIn, colour: "var(--mu)", dash: true },
      { id: "value", pts: hist.value, colour: "var(--ac)", dash: false, bold: true },
    ],
    height: 180, isPct: false,
    fmtY: (v, step) => "£" + num(v, step < 10 ? 1 : 0),
    onRead: (day) => {
      const v = hist.value.find((x) => x[0] === day)?.[1], c = inv.get(day);
      $("pf-read").innerHTML = `<b>${esc(fmtDay(day, { weekday: "short", day: "numeric", month: "short" }))}</b>: ` +
        (v == null ? '<span class="nd">no data</span>' : `${gbp(v)} · put in ${gbp(c)} · ${gbpSigned(v - c)}`);
    },
  });
  note.textContent = `To ${fmtDay(hist.last)}, the latest day all your funds have a price.` +
    (hist.worked ? ` Before ${fmtDay(p.as_of)}, worked back from your plans at each day's real price, so it's approximate.` : "");
}

function accountDetail(a, v, p, today) {
  const totalVal = v.value;
  const rows = v.rows.map((r) => {
    const share = totalVal && r.value != null ? (r.value / totalVal) * 100 : null;
    return `<tr><td><b>${esc(r.m?.short || r.h.market)}</b><br><span class="m">${units(r.units)} units${a.approx || r.estUnits ? " (approx)" : ""}${r.estUnits ? `, incl. ${units(r.estUnits)} estimated` : ""}<br>${r.m?.price != null ? `${money(r.m.price, r.m.kind)} on ${esc(fmtDay(r.m.price_date))}` : "price: no data"}${r.h.target != null ? `<br>${share == null ? "–" : num(share, 1)}% of pie · target ${r.h.target}%` : ""}</span></td>
      <td class="num">${gbp(r.value)}<br>${gbpSigned(r.gain)}<br><span class="m">${gbp(r.invested)} put in</span></td></tr>`;
  }).join("");
  const plans = a.plans.filter((pl) => !pl.until || pl.until >= today);
  const nexts = plans.map((pl) => ({ pl, d: nextDate(pl, today) })).filter((x) => x.d).sort((x, y) => (x.d < y.d ? -1 : 1));
  const split = a.holdings.some((h) => h.target != null)
    ? " (" + a.holdings.map((h) => `£${num((nexts[0]?.pl.amount ?? 0) * h.target / 100, 2)} ${esc(state.data?.markets.find((m) => m.id === h.market)?.short || h.market)}`).join(", ") + ")" : "";
  return `<table class="fc">${rows}</table>
    <p class="m">Gain is value minus what you put in. ${esc(a.name)}'s app may show a different % because it measures returns over time.</p>
    <p><b>Plan</b><br>${plans.map((pl) => esc(planText(pl))).join("<br>") || "None set"}</p>
    ${nexts[0] ? `<p><b>Next payment</b><br>${esc(fmtDay(nexts[0].d, { weekday: "short", day: "numeric", month: "short" }))}: £${num(nexts[0].pl.amount, 2)}${split}</p>` : plans.some((pl) => pl.every === "month" && !pl.day) ? '<p class="m">Add the day of the month your payment goes out to see the next date.</p>' : ""}
    ${v.buys.length ? `<p class="est"><b>Estimated buys since ${esc(fmtDay(p.as_of))}</b><br>${v.buys.map((b) => `${esc(fmtDay(b.date, { weekday: "short", day: "numeric", month: "short" }))}: £${num(b.amount, 2)} → ` + b.parts.map((pt) => `${units(pt.units)} ${esc(state.data?.markets.find((m) => m.id === pt.market)?.short || pt.market)} at ${pt.price ? money(pt.price.price, state.data?.markets.find((m) => m.id === pt.market)?.kind) + (pt.price.pending ? " (latest price; that day's isn't out yet)" : ` (${esc(fmtDay(pt.price.date))})`) : "no data"}`).join(", ")).join("<br>")}</p>` : ""}`;
}

/* ---------- editor ---------- */
function renderEditor(p) {
  const box = $("pf-editor"), host = $("pf-body");
  host.innerHTML = ""; box.hidden = false;
  const names = Object.fromEntries((state.data?.markets || []).map((m) => [m.id, m.short]));
  const field = (id, label, value, step = "any") => `<label class="fld" for="${id}"><span>${label}</span><input id="${id}" type="number" inputmode="decimal" step="${step}" min="0" value="${value ?? ""}"></label>`;
  let s = `<div class="card"><b>Update from your apps</b><p class="m">Enter today's units from each app, including recent buys. That replaces the estimated buys. Saved only on this phone.</p>`;
  (p?.accounts || []).forEach((a, ai) => {
    s += `<fieldset><legend>${esc(a.name)}</legend>`;
    a.holdings.forEach((h, hi) => {
      s += `<div class="fld-row"><span class="fld-name">${esc(names[h.market] || h.market)}</span>${field(`u-${ai}-${hi}`, "Units", h.units)}${field(`i-${ai}-${hi}`, "£ put in", h.invested)}</div>`;
    });
    a.plans.forEach((pl, pi) => {
      s += `<div class="fld-row"><span class="fld-name">${esc(planText(pl))}</span>${field(`pa-${ai}-${pi}`, "£ amount", pl.amount)}${pl.every === "month" ? field(`pd-${ai}-${pi}`, "Day of month", pl.day, "1") : ""}</div>`;
    });
    s += "</fieldset>";
  });
  s += `<div class="seg">${p ? '<button class="chip" type="button" id="pf-save">Save</button>' : ""}<button class="chip" type="button" id="pf-cancel">Cancel</button></div>
    <details><summary>Setup code</summary>
      <p class="m">Paste the code Claude gave you to load your accounts, or copy this phone's code to move it to another device.</p>
      <label class="fld" for="pf-code"><span>Code</span><textarea id="pf-code" rows="3" spellcheck="false"></textarea></label>
      <div class="seg"><button class="chip" type="button" id="pf-load">Load code</button>${p ? '<button class="chip" type="button" id="pf-copy">Copy this phone\'s code</button><button class="chip" type="button" id="pf-remove">Remove from this phone</button>' : ""}</div>
    </details><p class="m" id="pf-msg" aria-live="polite"></p></div>`;
  box.innerHTML = s;
  const msg = (t) => { $("pf-msg").textContent = t; };
  const done = (t) => { pfState.editing = false; pfState.msg = t || ""; renderPortfolio(state.data); };
  $("pf-cancel").addEventListener("click", () => done());
  $("pf-save")?.addEventListener("click", () => {
    const num0 = (id) => { const el = $(id); if (!el || el.value === "") return null; const v = Number(el.value); return isFinite(v) && v >= 0 ? v : NaN; };
    const next = JSON.parse(JSON.stringify(p));
    let bad = false;
    next.accounts.forEach((a, ai) => {
      a.holdings.forEach((h, hi) => {
        const u = num0(`u-${ai}-${hi}`), inv = num0(`i-${ai}-${hi}`);
        if (Number.isNaN(u) || Number.isNaN(inv)) bad = true;
        if (u !== h.units) a.approx = false;   // typed-in units are exact
        h.units = u; h.invested = inv;
      });
      a.plans.forEach((pl, pi) => {
        const amt = num0(`pa-${ai}-${pi}`), day = num0(`pd-${ai}-${pi}`);
        if (Number.isNaN(amt) || Number.isNaN(day) || (day != null && (day < 1 || day > 28 || day % 1))) bad = true;
        pl.amount = amt ?? pl.amount; if (pl.every === "month") pl.day = day;
      });
    });
    if (bad) { msg("Check the numbers: they must be zero or more, and the day must be 1 to 28."); return; }
    next.as_of = londonToday();
    done(savePortfolio(next) ? "Saved." : "Couldn't save on this phone (storage is blocked).");
  });
  $("pf-load").addEventListener("click", () => {
    try {
      const q = decodeCode($("pf-code").value);
      if (!q || !Array.isArray(q.accounts)) throw new Error("bad");
      done(savePortfolio(q) ? "Loaded." : "Couldn't save on this phone (storage is blocked).");
    } catch (e) { msg("That code didn't work. Copy it again in full and paste it here."); }
  });
  $("pf-copy")?.addEventListener("click", () => {
    const code = encodeCode(p); $("pf-code").value = code;
    navigator.clipboard?.writeText(code).then(() => msg("Copied."), () => { $("pf-code").select(); msg("Select the code and copy it."); });
  });
  $("pf-remove")?.addEventListener("click", () => {
    if ($("pf-remove").dataset.sure !== "1") { $("pf-remove").dataset.sure = "1"; $("pf-remove").textContent = "Tap again to remove"; return; }
    try { localStorage.removeItem(PF_KEY); } catch (e) { /* ignore */ }
    window.MW_SEED = null; done("Removed from this phone.");
  });
}

$("pf-edit").addEventListener("click", () => { pfState.editing = true; renderPortfolio(state.data); });
