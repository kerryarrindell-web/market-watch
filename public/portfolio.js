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
   enters real units, which replaces them.

   Trading 212 sync: the feed reads the Trading 212 Public API and writes
   data/t212.enc.json, encrypted to this phone's sync key (feed/t212.py). The
   private half of that key is kept in p.sync here, and travels only inside the
   setup code. When a sync can be read, the Trading 212 account uses its units
   and amounts put in instead of the manual ones, and no estimated buys are
   added for it. Monzo stays manual. */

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

/* ---------- Trading 212 sync ---------- */
const SYNC_ACCOUNT = "t212";
const SYNC_INFO = new TextEncoder().encode("market-watch t212 v1");   // must match feed/t212.py
const ECDH = { name: "ECDH", namedCurve: "P-256" };
const syncState = { ct: null, data: null, problem: "", busy: false };
const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
const syncSupported = () => !!(window.crypto && crypto.subtle);
const londonDateOf = (iso) => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/London" }).format(new Date(iso));

async function keyIdOf(raw) {
  const h = new Uint8Array(await crypto.subtle.digest("SHA-256", raw));
  return [...h.slice(0, 8)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
async function makeSyncKey() {
  const kp = await crypto.subtle.generateKey(ECDH, true, ["deriveBits"]);
  const raw = await crypto.subtle.exportKey("raw", kp.publicKey);
  return { public: b64u(raw), private: await crypto.subtle.exportKey("jwk", kp.privateKey), id: await keyIdOf(raw) };
}
async function decryptSync(rec, sync) {
  const priv = await crypto.subtle.importKey("jwk", sync.private, ECDH, false, ["deriveBits"]);
  const epk = await crypto.subtle.importKey("raw", unb64u(rec.epk), ECDH, false, []);
  const bits = await crypto.subtle.deriveBits({ name: "ECDH", public: epk }, priv, 256);
  const hk = await crypto.subtle.importKey("raw", bits, "HKDF", false, ["deriveKey"]);
  const aes = await crypto.subtle.deriveKey({ name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: SYNC_INFO },
    hk, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64u(rec.iv), additionalData: SYNC_INFO }, aes, unb64u(rec.ct));
  const d = JSON.parse(new TextDecoder().decode(pt));
  if (!d || typeof d.synced_at !== "string" || typeof d.holdings !== "object") throw new Error("bad sync");
  return d;
}

/* The latest readable sync for this phone, or null. Unlocking is async, so the
   first call starts it and the page re-renders when it's done. */
function syncFor(p) {
  const rec = state.t212, sync = p?.sync;
  if (!sync) { syncState.problem = ""; return null; }
  if (!syncSupported()) { syncState.problem = "This browser can't unlock the sync (it needs the app opened over https)."; return null; }
  if (!rec) { syncState.problem = "Waiting for the first sync. It runs with the next price update once the three GitHub secrets are set."; return null; }
  if (rec.key_id !== sync.id) { syncState.problem = "The feed is still using another sync key. Put this phone's sync key in the T212_SYNC_PUBLIC_KEY secret and the next update will use it."; return null; }
  if (syncState.ct !== rec.ct && !syncState.busy) {
    syncState.busy = true;
    decryptSync(rec, sync)
      .then((d) => { syncState.data = d; syncState.problem = ""; })
      .catch(() => { syncState.data = null; syncState.problem = "The synced file couldn't be unlocked with this phone's key."; })
      .finally(() => {
        syncState.ct = rec.ct; syncState.busy = false;
        if (pfState.editing) { const el = $("sync-status"); if (el) el.textContent = syncStatusText(p); }
        else renderPortfolio(state.data);
      });
  }
  return syncState.data;
}
function syncStatusText(p) {
  const sd = syncFor(p);
  return sd ? `Synced from Trading 212 at ${fmtDateTime(sd.synced_at)}.` : syncState.problem || "Unlocking…";
}

/* A copy of the portfolio with Trading 212's synced units and amounts put in. */
function applySync(p, sd) {
  if (!p || !sd) return p;
  const q = JSON.parse(JSON.stringify(p));
  for (const a of q.accounts) {
    if (a.id !== SYNC_ACCOUNT) continue;
    a.synced = sd.synced_at; a.approx = false;
    for (const h of a.holdings) {
      const s = sd.holdings[h.market];
      if (s) { h.units = s.units; h.invested = s.invested; }       // null stays null: shown as "no data"
    }
  }
  return q;
}
const syncFailed = () => state.updates?.t212?.ok === false;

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
  const buys = acc.synced ? [] : estimatedBuys(acc, markets, asOf, today);   // synced: the API's figures are exact
  const rows = acc.holdings.map((h) => {
    const m = markets[h.market];
    const extra = buys.flatMap((b) => b.parts.filter((p) => p.market === h.market));
    const estUnits = extra.reduce((t, p) => t + (p.units ?? 0), 0);
    const estPaid = extra.reduce((t, p) => t + p.amount, 0);
    const canEstimate = extra.every((p) => p.units != null);
    const u = h.units != null && canEstimate ? h.units + estUnits : null;
    const ok = m && m.status === "ok" && u != null;
    const value = ok ? u * m.price : null;
    // An estimated buy only shares in a price move if it was bought by the start of that move.
    const heldForMove = ok && m.move ? u - extra.reduce((t, p) => t + (p.price.date > m.move.from_date ? p.units : 0), 0) : null;
    const todayMove = heldForMove != null ? heldForMove * (m.price - m.move.from_price) : null;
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
   plotted. A synced account counts from its sync date and never adds
   estimated buys.
   `now` ({day, value, invested}) is the total shown at the top of the card. When
   it is newer than the last shared date and differs from it, it is added as the
   final point, so the chart always ends on the total. */
function portfolioHistory(p, markets, months, now) {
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
    const asOf = a.synced ? londonDateOf(a.synced) : p.as_of;
    for (const pl of a.plans) {
      const past = dueSince(pl, addDays(start, -1), asOf);
      const future = a.synced ? [] : dueSince(pl, asOf, last);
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
  if (value.length < 2) return null;
  const current = !!now && now.value != null && now.day > last &&
    (Math.abs(now.value - value.at(-1)[1]) >= 0.005 || Math.abs(now.invested - putIn.at(-1)[1]) >= 0.005);
  if (current) { value.push([now.day, now.value]); putIn.push([now.day, now.invested]); }
  return { value, putIn, start: dates[0], last, current, worked: events.some((e) => !e.after) };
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
  const host = $("pf-body"), saved = loadPortfolio();
  if ($("lookthrough")) $("lookthrough").hidden = true;   // shown again below when there is a portfolio
  $("pf-edit").hidden = !saved || pfState.editing;
  if (pfState.editing) { renderEditor(saved); return; }
  const p = applySync(saved, syncFor(saved));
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
  const estPending = allBuys.some((b) => b.parts.some((pt) => pt.price?.pending));
  const now = { day: today, value: total, invested };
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
    ${allBuys.length ? `<p class="est">Includes ${allBuys.length} estimated scheduled ${allBuys.length === 1 ? "buy" : "buys"} (£${num(estTotal, 2)}) since ${esc(fmtDay(p.as_of))}, at the feed's price for each day${estPending ? " (or the latest price where that day's isn't out yet)" : ""}. Tap Update and enter units from your apps to make it exact.</p>` : ""}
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
      <span class="sub">${(() => { const c = changeLine(v.rows, today); return `${esc(c.label)} ${gbpSigned(c.value)}`; })()}</span>${v.buys.length ? `<span class="est">Incl. ${v.buys.length} estimated ${v.buys.length === 1 ? "buy" : "buys"}</span>` : ""}${syncLine(a)}</button>
      ${open ? `<div class="more">${accountDetail(a, v, p, today)}</div>` : ""}</article>`;
  });
  const manual = p.accounts.filter((a) => !a.synced).map((a) => a.name);
  const asOfText = esc(fmtDay(p.as_of, { day: "numeric", month: "short", year: "numeric" }));
  const updatedText = manual.length === p.accounts.length ? `Last updated from your apps on ${asOfText}.`
    : manual.length ? `${esc(manual.join(" and "))} last updated from ${manual.length === 1 ? "its app" : "their apps"} on ${asOfText}.` : "";
  const syncNote = saved.sync && !p.accounts.some((a) => a.synced) && syncState.problem ? ` Trading 212 sync: ${esc(syncState.problem)}` : "";
  s += `</div><p class="m">Values are your units × the latest prices above. Saved only on this phone. ${updatedText}${syncNote}${pfState.msg ? " " + esc(pfState.msg) : ""}</p>`;
  host.innerHTML = s;
  drawPortfolioChart(p, markets, now);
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
    drawPortfolioChart(p, markets, now);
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

function drawPortfolioChart(p, markets, now) {
  const hist = portfolioHistory(p, markets, pfState.range === "3M" ? 3 : 1, now);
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
  const since = p.accounts.map((a) => `${a.name} ${fmtDay(a.synced ? londonDateOf(a.synced) : p.as_of)}`).join(", ");
  const held = [...new Set(p.accounts.flatMap((a) => a.holdings.map((h) => h.market)))];
  const older = held.filter((id) => markets[id].price_date < now.day).map((id) => `${markets[id].short} ${fmtDay(markets[id].price_date)}`);
  note.textContent = (hist.current
    ? `Ends on your total now${older.length ? `, using the latest price out (${older.join(", ")})` : ""}. Other days are shown up to ${fmtDay(hist.last)}, the latest day all your funds have a price.`
    : `To ${fmtDay(hist.last)}, the latest day all your funds have a price.`) +
    (hist.worked ? ` Before each account's latest figures (${since}), worked back from your plans at each day's real price, so it's approximate.` : "");
}

function syncLine(a) {
  if (!a.synced) return "";
  return `<span class="sub">Synced from Trading 212 at ${esc(fmtDateTime(a.synced))}</span>` +
    (syncFailed() ? `<span class="est">⚠ Latest sync failed at ${esc(fmtDateTime(state.updates.t212.last_attempt))}</span>` : "");
}

function accountDetail(a, v, p, today) {
  const totalVal = v.value;
  const rows = v.rows.map((r) => {
    const share = totalVal && r.value != null ? (r.value / totalVal) * 100 : null;
    return `<tr><td><b>${esc(r.m?.short || r.h.market)}</b><br><span class="m">${units(r.units)} units${a.approx || r.estUnits ? " (approx)" : ""}${r.estUnits ? `, incl. ${units(r.estUnits)} estimated` : ""}<br>${r.m?.price != null ? `${money(r.m.price, r.m.kind)} on ${esc(fmtDay(r.m.price_date))}` : "price: no data"}${r.h.target != null ? `<br>${share == null ? "–" : num(share, 1)}% of pie · target ${r.h.target}%` : ""}</span></td>
      <td class="num">${gbp(r.value)}<br>${gbpSigned(r.gain)}<br><span class="m">${gbp(r.invested)} put in</span></td></tr>`;
  }).join("");
  const plans = a.plans.filter((pl) => !pl.until || pl.until >= today);
  // Synced: that day's buy is already in the synced figures, so the next one is after the sync date.
  const after = a.synced ? addDays(londonDateOf(a.synced), 1) : today;
  const from = after > today ? after : today;
  const nexts = plans.map((pl) => ({ pl, d: nextDate(pl, from) })).filter((x) => x.d).sort((x, y) => (x.d < y.d ? -1 : 1));
  const split = a.holdings.some((h) => h.target != null)
    ? " (" + a.holdings.map((h) => `£${num((nexts[0]?.pl.amount ?? 0) * h.target / 100, 2)} ${esc(state.data?.markets.find((m) => m.id === h.market)?.short || h.market)}`).join(", ") + ")" : "";
  return `<table class="fc">${rows}</table>
    ${a.synced ? `<p class="m">Units and amounts put in synced from Trading 212 at ${esc(fmtDateTime(a.synced))}, so no buys are estimated for this account.</p>` : ""}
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
  const sd = syncFor(p);
  const isSynced = (a) => !!sd && a.id === SYNC_ACCOUNT;
  let s = `<div class="card"><b>Update from your apps</b><p class="m">Enter today's units from each app, including recent buys. That replaces the estimated buys. Saved only on this phone.</p>`;
  (p?.accounts || []).forEach((a, ai) => {
    s += `<fieldset><legend>${esc(a.name)}</legend>`;
    if (isSynced(a)) s += `<p class="m">Synced from Trading 212 at ${esc(fmtDateTime(sd.synced_at))}. Units and £ put in update automatically.</p>`;
    a.holdings.forEach((h, hi) => {
      const sh = isSynced(a) ? sd.holdings[h.market] : null;
      s += sh
        ? `<div class="fld-row"><span class="fld-name">${esc(names[h.market] || h.market)}</span><span class="fld"><span>Units</span>${units(sh.units)}</span><span class="fld"><span>£ put in</span>${gbp(sh.invested)}</span></div>`
        : `<div class="fld-row"><span class="fld-name">${esc(names[h.market] || h.market)}</span>${field(`u-${ai}-${hi}`, "Units", h.units)}${field(`i-${ai}-${hi}`, "£ put in", h.invested)}</div>`;
    });
    a.plans.forEach((pl, pi) => {
      s += `<div class="fld-row"><span class="fld-name">${esc(planText(pl))}</span>${field(`pa-${ai}-${pi}`, "£ amount", pl.amount)}${pl.every === "month" ? field(`pd-${ai}-${pi}`, "Day of month", pl.day, "1") : ""}</div>`;
    });
    s += "</fieldset>";
  });
  s += `<div class="seg">${p ? '<button class="chip" type="button" id="pf-save">Save</button>' : ""}<button class="chip" type="button" id="pf-cancel">Cancel</button></div>
    <details><summary>Setup code</summary>
      <p class="m">Paste the code Claude gave you to load your accounts, or copy this phone's code to move it to another device. It includes your Trading 212 sync key, so keep it private.</p>
      <label class="fld" for="pf-code"><span>Code</span><textarea id="pf-code" rows="3" spellcheck="false"></textarea></label>
      <div class="seg"><button class="chip" type="button" id="pf-load">Load code</button>${p ? '<button class="chip" type="button" id="pf-copy">Copy this phone\'s code</button><button class="chip" type="button" id="pf-remove">Remove from this phone</button>' : ""}</div>
    </details>
    ${p ? `<details${p.sync && !pfState.syncOpen ? "" : " open"}><summary>Trading 212 sync</summary>${syncSetup(p)}</details>` : ""}
    <p class="m" id="pf-msg" aria-live="polite"></p></div>`;
  box.innerHTML = s;
  const msg = (t) => { $("pf-msg").textContent = t; };
  const done = (t) => { pfState.editing = false; pfState.syncOpen = false; pfState.msg = t || ""; renderPortfolio(state.data); };
  $("pf-cancel").addEventListener("click", () => done());
  $("pf-save")?.addEventListener("click", () => {
    const num0 = (id) => { const el = $(id); if (!el || el.value === "") return null; const v = Number(el.value); return isFinite(v) && v >= 0 ? v : NaN; };
    const next = JSON.parse(JSON.stringify(p));
    let bad = false;
    next.accounts.forEach((a, ai) => {
      a.holdings.forEach((h, hi) => {
        if (!$(`u-${ai}-${hi}`)) return;        // synced holding: no inputs, keep what's saved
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
  $("sync-make")?.addEventListener("click", async () => {
    try {
      const next = JSON.parse(JSON.stringify(p));
      next.sync = await makeSyncKey();
      if (!savePortfolio(next)) { msg("Couldn't save on this phone (storage is blocked)."); return; }
      syncState.ct = null; syncState.data = null; pfState.syncOpen = true;
      renderEditor(next);
    } catch (e) { msg("This browser couldn't make a sync key."); }
  });
  $("sync-copy")?.addEventListener("click", () => {
    const k = p.sync.public;
    navigator.clipboard?.writeText(k).then(() => msg("Sync key copied."), () => { $("sync-key").select(); msg("Select the key and copy it."); });
  });
  $("sync-off")?.addEventListener("click", () => {
    const b = $("sync-off");
    if (b.dataset.sure !== "1") { b.dataset.sure = "1"; b.textContent = "Tap again to turn off"; return; }
    const next = JSON.parse(JSON.stringify(p)); delete next.sync;
    syncState.ct = null; syncState.data = null;
    done(savePortfolio(next) ? "Trading 212 sync turned off on this phone." : "Couldn't save on this phone (storage is blocked).");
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

function syncSetup(p) {
  if (!syncSupported()) return '<p class="m">This browser can\'t do the sync (it needs the app opened over https).</p>';
  if (!p.sync) return `<p class="m">Let the feed read your Trading 212 holdings automatically, so you don't type them in. Only this phone can read what it saves.</p>
    <div class="seg"><button class="chip" type="button" id="sync-make">Set up sync</button></div>`;
  return `<p class="m" id="sync-status" aria-live="polite">${esc(syncStatusText(p))}</p>
    <label class="fld" for="sync-key"><span>This phone's sync key (it can only lock data, not unlock it)</span>
      <textarea id="sync-key" rows="3" readonly spellcheck="false">${esc(p.sync.public)}</textarea></label>
    <div class="seg"><button class="chip" type="button" id="sync-copy">Copy sync key</button><button class="chip" type="button" id="sync-off">Turn off sync</button></div>
    <ol class="m">
      <li>In Trading 212, go to Settings → API and make a key with read access to your portfolio only (no trading). Copy its key and secret.</li>
      <li>In GitHub, open market-watch → Settings → Secrets and variables → Actions, and add three secrets: <b>T212_API_KEY</b>, <b>T212_API_SECRET</b>, and <b>T212_SYNC_PUBLIC_KEY</b> (the sync key above).</li>
      <li>The next price update syncs. Other phones get the key from this phone's setup code.</li>
    </ol>`;
}

$("pf-edit").addEventListener("click", () => { pfState.editing = true; renderPortfolio(state.data); });
