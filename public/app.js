"use strict";
/* Market watch: renders data/prices.json (the feed) and data/commentary.json.
   Every figure on screen comes from those files. Nothing is estimated: a missing
   value is shown as "no data". */

const FEED_URL = "data/prices.json";
const COMMENTARY_URL = "data/commentary.json";
const HOLDINGS_URL = "data/holdings.json";
const T212_URL = "data/t212.enc.json";        // Trading 212 sync, encrypted to the phone (portfolio.js)
const AUTO_REFRESH_MS = 5 * 60 * 1000;
/* ---------- UK trading calendar (same rules as feed/calendar_uk.py) ---------- */
const EXTRA_HOLIDAYS = new Set([]);           // one-off bank holidays, "YYYY-MM-DD"
const isoUTC = (y, m, d) => new Date(Date.UTC(y, m - 1, d)).toISOString().slice(0, 10);
function easterSunday(y) {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4;
  const f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  return [Math.floor((h + l - 7 * m + 114) / 31), ((h + l - 7 * m + 114) % 31) + 1];
}
const holidayCache = {};
function bankHolidays(y) {
  if (holidayCache[y]) return holidayCache[y];
  const wd = (iso) => new Date(iso + "T00:00:00Z").getUTCDay();
  const plus = (iso, n) => new Date(Date.parse(iso + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10);
  const [em, ed] = easterSunday(y), easter = isoUTC(y, em, ed);
  const firstMon = (mo) => { const s = isoUTC(y, mo, 1); return plus(s, (8 - wd(s)) % 7); };
  const lastMon = (mo) => { const e = new Date(Date.UTC(y, mo, 0)).toISOString().slice(0, 10); return plus(e, -((wd(e) + 6) % 7)); };
  const out = new Set([plus(easter, -2), plus(easter, 1), firstMon(5), lastMon(5), lastMon(8)]);
  const ny = isoUTC(y, 1, 1); out.add(plus(ny, { 6: 2, 0: 1 }[wd(ny)] || 0));
  const xmas = isoUTC(y, 12, 25), xw = wd(xmas);
  if (xw === 6) [27, 28].forEach((d) => out.add(isoUTC(y, 12, d)));
  else if (xw === 0) [26, 27].forEach((d) => out.add(isoUTC(y, 12, d)));
  else if (xw === 5) [25, 28].forEach((d) => out.add(isoUTC(y, 12, d)));
  else [25, 26].forEach((d) => out.add(isoUTC(y, 12, d)));
  EXTRA_HOLIDAYS.forEach((d) => d.startsWith(String(y)) && out.add(d));
  return (holidayCache[y] = out);
}
const isTradingDay = (iso) => { const w = new Date(iso + "T00:00:00Z").getUTCDay(); return w >= 1 && w <= 5 && !bankHolidays(+iso.slice(0, 4)).has(iso); };
function prevTradingDay(iso) {
  let t = Date.parse(iso + "T00:00:00Z");
  do { t -= 864e5; } while (!isTradingDay(new Date(t).toISOString().slice(0, 10)));
  return new Date(t).toISOString().slice(0, 10);
}
/* The newest price date each market should have by now. ETFs: today once trading has
   run a while (prices are 15 min delayed); funds: the previous trading day. */
function expectedDate(kind, nowMs = Date.now()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(nowMs)).map((x) => [x.type, x.value]));
  const today = `${p.year}-${p.month}-${p.day}`, hm = +p.hour * 60 + +p.minute;
  if (kind === "etf" && isTradingDay(today) && hm >= 8 * 60 + 45) return today;
  return prevTradingDay(today);
}
const outOfDate = (m, nowMs) => (m.status === "ok" && m.price_date < expectedDate(m.kind, nowMs) ? expectedDate(m.kind, nowMs) : null);
const shortDay = (iso) => fmtDay(iso, { weekday: "short", day: "numeric", month: "short" });
const STATUS_URL = "data/status.json";
const DASHED = new Set(["hsbc"]);              // HSBC tracks the same index as VWRP: same colour, dashed

const $ = (id) => document.getElementById(id);
const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https:\/\//.test(u || "") ? esc(u) : "#");
const link = (s) => `<a href="${safeUrl(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a>`;

/* ---------- dates (feed dates are London calendar dates, "YYYY-MM-DD") ---------- */
const dayMs = (s) => { const [y, m, d] = s.split("-").map(Number); return Date.UTC(y, m - 1, d); };
const fmtDay = (s, o = { day: "numeric", month: "short" }) => new Date(dayMs(s)).toLocaleDateString("en-GB", { ...o, timeZone: "UTC" });
const londonToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/London" }).format(new Date());
const fmtTime = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/London" });
const fmtDateTime = (iso) => new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/London" });

function weekdaysMissed(priceDay, today) {
  let n = 0;
  for (let t = dayMs(priceDay) + 864e5; t < dayMs(today); t += 864e5) {
    const wd = new Date(t).getUTCDay();
    if (wd !== 0 && wd !== 6) n++;
  }
  return n;
}

/* ---------- formatting ---------- */
const dp = (kind) => (kind === "fund" ? 4 : 2);
const money = (v, kind) => (v == null ? '<span class="nd">no data</span>'
  : "£" + v.toLocaleString("en-GB", { minimumFractionDigits: dp(kind), maximumFractionDigits: dp(kind) }));
const num = (v, d = 2) => v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
const signed = (v, d = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + num(Math.abs(v), d) + "%";
const cls = (v) => (v > 0 ? "u" : v < 0 ? "d" : "f");
function tag(v, d = 2, arrows = true) {
  if (v == null || !isFinite(v)) return '<span class="nd">no data</span>';
  const arrow = !arrows ? "" : v > 0 ? "▲ " : v < 0 ? "▼ " : "";
  return `<span class="tag ${cls(v)}">${arrow}${signed(v, d)}</span>`;
}
const colour = (id) => `var(--s-${id})`;

/* ---------- state ---------- */
const state = { data: null, commentary: null, range: "1M", view: "bars", focus: null, open: null, tileRange: {}, lastLoad: 0, firstPaint: true, status: "" };

/* ---------- loading ---------- */
async function getJSON(url) {
  const r = await fetch(`${url}?t=${Date.now()}`, { cache: "no-store" });
  if (r.status === 401) { location.assign("login"); throw new Error("sign-in needed"); }   // private host: session ended
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return { json: await r.json(), offline: r.headers.get("X-Market-Watch-Offline") === "1" };
}

async function load(manual = false) {
  const btn = $("refresh");
  btn.disabled = true; btn.textContent = "Refreshing…";
  try {
    const [feed, comm, hold, stat, sync] = await Promise.all([getJSON(FEED_URL), getJSON(COMMENTARY_URL).catch(() => null),
      getJSON(HOLDINGS_URL).catch(() => null), getJSON(STATUS_URL).catch(() => null), getJSON(T212_URL).catch(() => null)]);
    if (stat) state.updates = stat.json;
    if (sync) state.t212 = sync.json;
    state.data = feed.json;
    if (comm) state.commentary = comm.json;
    if (hold) state.holdings = hold.json;
    state.status = feed.offline || navigator.onLine === false
      ? "Offline: showing the last saved prices."
      : manual ? "Feed refreshed." : "";
  } catch (e) {
    state.status = state.data ? "Couldn't reach the feed, so these are the last prices loaded." : "Couldn't reach the feed.";
  } finally {
    state.lastLoad = Date.now();
    btn.disabled = false; btn.textContent = "Refresh";
    render();
    splash.done();
  }
}

/* ---------- charts ---------- */
function niceStep(span, target = 4) {
  const raw = span / target, mag = 10 ** Math.floor(Math.log10(raw || 1));
  return [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw) || mag * 10;
}

/* lines: [{id, pts:[[dateStr, value]], colour, dash}]; real points only.
   A gap of more than 5 days is drawn as a break, never bridged. */
function drawChart(host, { lines, height = 236, isPct = true, fmtY, onRead }) {
  const W = 330, H = height, L = 44, R = 8, T = 10, B = 22;
  const all = lines.flatMap((l) => l.pts);
  if (!all.length) { host.innerHTML = '<p class="nd">No data for this period.</p>'; return; }
  const xs = all.map((p) => dayMs(p[0])), ys = all.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = Math.min(...ys, ...(isPct ? [0] : [])), y1 = Math.max(...ys, ...(isPct ? [0] : []));
  if (y0 === y1) { y0 -= 1; y1 += 1; }
  const step = niceStep(y1 - y0);
  y0 = Math.floor(y0 / step) * step; y1 = Math.ceil(y1 / step) * step;
  const X = (ms) => L + ((ms - x0) / Math.max(1, x1 - x0)) * (W - L - R);
  const Y = (v) => T + ((y1 - v) / (y1 - y0)) * (H - T - B);

  let s = "";
  for (let v = y0; v <= y1 + step / 2; v += step) {
    const zero = isPct && Math.abs(v) < step / 1000;
    s += `<line class="${zero ? "zeroline" : "gridline"}" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    s += `<text x="0" y="${Y(v) + 4}">${esc(fmtY(v, step))}</text>`;
  }
  for (const l of lines) {
    const segs = []; let cur = [];
    l.pts.forEach((p, i) => {
      if (i && dayMs(p[0]) - dayMs(l.pts[i - 1][0]) > 5 * 864e5) { segs.push(cur); cur = []; }
      cur.push(p);
    });
    segs.push(cur);
    for (const seg of segs) {
      const pts = seg.map((p) => `${X(dayMs(p[0])).toFixed(1)},${Y(p[1]).toFixed(1)}`).join(" ");
      if (seg.length === 1) { const [cx, cy] = pts.split(","); s += `<circle cx="${cx}" cy="${cy}" r="2" style="fill:${l.colour}"/>`; continue; }
      s += l.dash
        ? `<polyline class="dashline" fill="none" stroke-width="${l.bold ? 3 : 2}" stroke-dasharray="5 4" style="stroke:${l.colour};stroke-opacity:${l.dim ? 0.15 : 1}" points="${pts}"/>`
        : `<polyline class="line" pathLength="1" fill="none" stroke-width="${l.bold ? 3 : 2}" style="stroke:${l.colour};stroke-opacity:${l.dim ? 0.15 : 1}" points="${pts}"/>`;
    }
  }
  const first = all.reduce((a, p) => (p[0] < a ? p[0] : a), all[0][0]);
  const last = all.reduce((a, p) => (p[0] > a ? p[0] : a), all[0][0]);
  s += `<text x="${L}" y="${H - 6}">${esc(fmtDay(first))}</text><text x="${W - R}" y="${H - 6}" text-anchor="end">${esc(fmtDay(last))}</text>`;
  s += `<g class="cur" visibility="hidden"><line class="cursor" y1="${T}" y2="${H - B}"/>${lines.map((l) => `<circle r="3.5" data-id="${esc(l.id)}" style="fill:${l.colour}"/>`).join("")}</g>`;
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Line chart">${s}</svg>`;

  const svg = host.querySelector("svg"), cur = svg.querySelector(".cur");
  const dates = [...new Set(all.map((p) => p[0]))].sort();
  const lookup = lines.map((l) => new Map(l.pts));
  const read = (ev) => {
    const r = svg.getBoundingClientRect();
    const x = ((ev.clientX - r.left) / r.width) * W;
    const ms = x0 + ((x - L) / (W - L - R)) * (x1 - x0);
    let best = dates[0];
    for (const d of dates) if (Math.abs(dayMs(d) - ms) < Math.abs(dayMs(best) - ms)) best = d;
    const cx = X(dayMs(best));
    cur.setAttribute("visibility", "visible");
    cur.querySelector("line").setAttribute("x1", cx); cur.querySelector("line").setAttribute("x2", cx);
    lines.forEach((l, i) => {
      const c = cur.querySelector(`circle[data-id="${CSS.escape(l.id)}"]`), v = lookup[i].get(best);
      if (v == null) c.setAttribute("visibility", "hidden");
      else { c.setAttribute("visibility", "visible"); c.setAttribute("cx", cx); c.setAttribute("cy", Y(v)); }
    });
    onRead(best, lines.map((l, i) => [l, lookup[i].get(best)]));
  };
  svg.addEventListener("pointerdown", read);
  svg.addEventListener("pointermove", read);
  svg.addEventListener("click", (e) => e.stopPropagation());
}

const pctAxis = (v, step) => (v > 0 ? "+" : v < 0 ? "−" : "") + num(Math.abs(v), step < 1 ? 1 : 0) + "%";

/* ---------- sections ---------- */
function renderHeader(d) {
  const today = londonToday();
  $("today").textContent = fmtDay(today, { weekday: "long", day: "numeric", month: "long" });
  // "Today" only for moves that end today; otherwise say which day the moves are to.
  const moved = (d?.markets || []).filter((m) => m.status === "ok" && m.move);
  const todays = moved.filter((m) => m.move.to_date === today);
  const set = todays.length ? todays : moved;
  const toDates = [...new Set(set.map((m) => m.move.to_date))].sort();
  const avgOf = set.length ? set.reduce((t, m) => t + m.move.pct, 0) / set.length : null;
  $("avg-label").textContent = todays.length
    ? `Average of today's moves (${todays.length} of ${(d?.markets || []).length} markets have a price for today). Simple average, not weighted.`
    : `Average of each market's latest move, to ${toDates.map(shortDay).join(" / ")}. No market has a price for today yet. Simple average, not weighted.`;
  const h = avgOf == null ? null : { average_move_pct: avgOf, up: set.filter((m) => m.move.pct > 0).length,
    down: set.filter((m) => m.move.pct < 0).length, flat: set.filter((m) => m.move.pct === 0).length,
    no_data: (d?.markets || []).filter((m) => m.status !== "ok").length };
  const avg = $("avg");
  if (h && h.average_move_pct != null) {
    const target = h.average_move_pct;
    avg.className = "big " + cls(target);
    if (state.firstPaint && !reduced()) {
      const t0 = performance.now();
      const step = (t) => { const k = Math.min(1, (t - t0) / 900), v = target * (1 - (1 - k) ** 3); avg.textContent = signed(v); if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    } else avg.textContent = signed(target);
    $("count").innerHTML = `<span class="u">${h.up} up</span><span class="d">${h.down} down</span>` +
      (h.flat ? `<span class="f">${h.flat} flat</span>` : "") + (h.no_data ? `<span class="f">${h.no_data} no data</span>` : "");
  } else { avg.className = "big"; avg.textContent = "no data"; $("count").textContent = ""; }
  $("updated").textContent = d
    ? `Prices checked ${fmtDateTime(d.generated_at)} (London). ${state.status}`.trim()
    : state.status || "Loading prices…";
}

/* A data file is stale when a whole weekday has passed since it was last
   updated (it updates every weekday evening, so one missed evening shows). */
const londonDayOf = (iso) => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/London" }).format(new Date(iso));
const isStale = (iso) => !iso || weekdaysMissed(londonDayOf(iso), londonToday()) > 0;

/* London wall-clock time, as minutes since 1970 on a UTC-shaped scale (fine for comparing). */
function londonWall(t) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute) / 60000;
}
/* Same timetable as feed/schedule.py: hourly 08:00-17:00 and 19:00 Mon-Fri, 09:00 Sat. */
function lastPriceSlot(nowMs = Date.now()) {
  const now = londonWall(nowMs), dayStart = Math.floor(now / 1440) * 1440;
  for (let back = 0; back < 8; back++) {
    const d = dayStart - back * 1440, wd = new Date(d * 60000).getUTCDay();   // 0 = Sunday
    const times = wd >= 1 && wd <= 5 ? [19 * 60, ...Array.from({ length: 10 }, (_, i) => 17 * 60 - i * 60)] : wd === 6 ? [9 * 60] : [];
    for (const m of times) if (d + m <= now) return d + m;
  }
  return null;
}
const SLOT_GRACE_MIN = 40;   // allow a run time to finish and GitHub to be a little late
/* Late = the most recent slot that is more than SLOT_GRACE_MIN old hasn't been delivered. */
function pricesLate(generatedAt, nowMs = Date.now()) {
  const slot = lastPriceSlot(nowMs - SLOT_GRACE_MIN * 60000);
  if (slot == null) return null;
  return londonWall(generatedAt) < slot - 2 ? slot : null;
}
const slotLabel = (m) => { const d = new Date(m * 60000); return d.toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }); };

function updateWarnings(d, c) {
  const out = [], u = state.updates || {};
  const failed = (name) => u[name] && u[name].ok === false;
  if (d && failed("prices"))
    out.push(`The price update failed at ${fmtDateTime(u.prices.last_attempt)}. Showing prices from ${fmtDateTime(d.generated_at)}.`);
  else if (d && pricesLate(d.generated_at) != null)
    out.push(`Prices are late: the ${slotLabel(pricesLate(d.generated_at))} update hasn't arrived. Last update ${fmtDateTime(d.generated_at)}.`);
  const briefingAt = c?.updated;
  if (c && (failed("briefing") || c.status === "failed"))
    out.push(`The briefing update failed at ${fmtDateTime(u.briefing?.last_attempt || c.last_attempt)}. Showing the version from ${briefingAt ? fmtDateTime(briefingAt) : "earlier"}.`);
  else if (c && isStale(briefingAt))
    out.push(`The briefing hasn't updated since ${briefingAt ? fmtDateTime(briefingAt) : "it was first written"}.`);
  return out;
}

function warningsFor(d) {
  const out = updateWarnings(d, state.commentary), today = londonToday();
  for (const m of d.markets) {
    if (m.status !== "ok") { out.push(`${m.short}: no data.`); continue; }
    const want = outOfDate(m);
    if (want) out.push(m.kind === "fund" && m.price_date === prevTradingDay(want) ? `${m.short}: awaiting ${shortDay(want)}’s fund price. Latest available: ${shortDay(m.price_date)}.` : `${m.short}: price is out of date. Latest is ${shortDay(m.price_date)}; ${shortDay(want)}’s is missing.`);
  }
  for (const w of d.warnings) if (w.type === "weekly_fall" || w.type === "source_mismatch") out.push(w.text);
  return out;
}

function renderWarnings(d) {
  const box = $("warnings"), list = d ? warningsFor(d) : [];
  box.hidden = !list.length;
  box.innerHTML = list.map((t) => `<div>⚠ ${esc(t)}</div>`).join("");
}

function tileSeries(m, range) {
  const months = range === "3M" ? 3 : 1;
  const end = m.history.at(-1)[0];
  const [y, mo, dd] = end.split("-").map(Number);
  const start = new Date(Date.UTC(y, mo - 1 - months, Math.min(dd, 28))).toISOString().slice(0, 10);
  return m.history.filter((p) => p[0] >= start);
}

function sparkSVG(pts) {
  if (pts.length < 2) return "";
  const v = pts.map((p) => p[1]), up = v.at(-1) >= v[0], lo = Math.min(...v), hi = Math.max(...v);
  const xy = v.map((y, k) => `${((k * 300) / (v.length - 1)).toFixed(1)},${(36 - ((y - lo) / ((hi - lo) || 1)) * 32).toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 300 40" preserveAspectRatio="none" aria-hidden="true"><polyline class="line" pathLength="1" fill="none" stroke-width="2" vector-effect="non-scaling-stroke" style="stroke:var(${up ? "--gain" : "--loss"})" points="${xy}"/></svg>`;
}

function renderTiles(d) {
  const host = $("tiles"), today = londonToday();
  host.innerHTML = "";
  (d?.markets || []).forEach((m, i) => {
    const ok = m.status === "ok", mv = ok && m.move ? m.move.pct : null;
    const tile = document.createElement("article");
    tile.className = "tile" + (state.open === m.id ? " open" : "");
    if (state.firstPaint) tile.style.animationDelay = i * 70 + "ms";
    const want = ok ? outOfDate(m) : null;
    const when = !ok ? "" : m.price_date === today
      ? (m.price_is_close === false ? "Today, live (15 min delayed)" : "Today")
      : `${m.kind === "fund" ? "Priced" : "Close"} ${shortDay(m.price_date)}`;
    const fall = (d.warnings || []).some((w) => w.type === "weekly_fall" && w.market === m.id);
    const head = `<button class="tile-head" type="button" aria-expanded="${state.open === m.id}" aria-controls="more-${esc(m.id)}">
      <span class="name">${esc(m.short)}</span><span class="sub">${esc(m.name)}</span>
      <span class="p">${ok ? money(m.price, m.kind) : '<span class="nd">no data</span>'}</span>
      ${ok ? tag(mv) : ""}${ok && m.move && m.move.to_date !== today ? `<span class="sub">change on ${esc(shortDay(m.move.to_date))}</span>` : ""}
      <span class="sub">${esc(when)}</span>
      ${want ? `<span class="old">⚠ ${m.kind === "fund" && m.price_date === prevTradingDay(want) ? `Awaiting ${esc(shortDay(want))}’s fund price` : `Out of date: ${esc(shortDay(want))}’s price is missing`}</span>` : ""}${fall ? '<span class="old">⚠ Down 5%+ this week</span>' : ""}
      ${ok ? sparkSVG(tileSeries(m, "1M")) : ""}</button>`;
    tile.innerHTML = head + `<div class="more" id="more-${esc(m.id)}" ${state.open === m.id ? "" : "hidden"}></div>`;
    tile.querySelector(".tile-head").addEventListener("click", () => {
      state.open = state.open === m.id ? null : m.id;
      renderTiles(state.data);
      if (state.open) host.querySelector(".tile.open")?.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
    });
    host.appendChild(tile);
    if (state.open === m.id) renderTileMore(tile.querySelector(".more"), m, d);
  });
}

function renderTileMore(box, m, d) {
  if (m.status !== "ok") { box.innerHTML = `<p class="nd">No data. ${esc(m.error || "")}</p>`; return; }
  const range = state.tileRange[m.id] || "1M";
  const pts = tileSeries(m, range);
  const t = d.totals, cc = m.cross_check;
  const ccText = !cc ? "" : cc.status === "agrees" ? `Matches FT on the last ${cc.dates_checked} prices`
    : cc.status === "disagrees" ? "⚠ Disagrees with FT" : cc.status === "no_overlap" ? "FT has no matching dates yet" : "FT check unavailable";
  const lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[1]));
  box.innerHTML = `
    <div class="seg" role="group" aria-label="${esc(m.short)} chart period">
      ${["1M", "3M"].map((r) => `<button class="chip" type="button" data-r="${r}" aria-pressed="${r === range}">${r === "1M" ? "1 month" : "3 months"}</button>`).join("")}
    </div>
    <div class="m rd" aria-live="polite">Slide across to read each day</div>
    <div class="tchart"></div>
    <dl class="kv">
      <dt>Latest move</dt><dd>${m.move ? `${tag(m.move.pct)} <span class="m">${esc(fmtDay(m.move.from_date))} → ${esc(fmtDay(m.move.to_date))}</span>` : '<span class="nd">no data</span>'}</dd>
      <dt>Week</dt><dd>${tag(t?.week?.pct?.[m.id])}</dd>
      <dt>Month</dt><dd>${tag(t?.month?.pct?.[m.id])}</dd>
      <dt>${range === "1M" ? "1-month" : "3-month"} range</dt><dd>${money(lo, m.kind)} – ${money(hi, m.kind)}</dd>
      <dt>ISIN</dt><dd>${esc(m.isin)}</dd>
    </dl>
    <p class="m">${esc(m.pricing)}.${m.kind === "etf" && m.market_time ? " Last trade " + esc(fmtDateTime(m.market_time)) + " (delayed)." : ""} ${esc(ccText)}${m.carried_over ? " ⚠ The latest download failed; showing the last saved prices." : ""}</p>`;
  box.querySelectorAll("[data-r]").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation(); state.tileRange[m.id] = b.dataset.r; renderTileMore(box, m, d);
  }));
  const start = pts[0]?.[1];
  drawChart(box.querySelector(".tchart"), {
    lines: [{ id: m.id, pts, colour: colour(m.id), dash: false }], height: 170, isPct: false,
    fmtY: (v, step) => "£" + num(v, step < 0.1 ? 2 : step < 1 ? 1 : 0),
    onRead: (day, vals) => {
      const v = vals[0][1];
      box.querySelector(".rd").innerHTML = `${esc(fmtDay(day, { weekday: "short", day: "numeric", month: "short" }))}: ` +
        (v == null ? '<span class="nd">no data</span>' : `${money(v, m.kind)} · ${tag(((v / start) - 1) * 100)} since ${esc(fmtDay(pts[0][0]))}`);
    },
  });
}

function renderTotals(d) {
  const t = d?.totals, host = $("totals");
  if (!t) { host.innerHTML = '<div class="card nd" style="grid-column:1/-1">No data: totals need prices for all five markets.</div>'; return; }
  const names = Object.fromEntries(d.markets.map((m) => [m.id, m.short]));
  const card = (label, p) => `<div class="card"><div class="m">${label}</div>${p
    ? `<span class="fig ${cls(p.average_pct)}">${signed(p.average_pct)}</span><span class="m">${esc(fmtDay(p.from_date))} → ${esc(fmtDay(p.to_date))}</span>`
    : '<span class="fig nd">no data</span>'}</div>`;
  const dayLabel = t.today && t.today.to_date === londonToday() ? "Today" : "Latest day";
  $("h-tot").textContent = `${dayLabel}, week and month`;
  host.innerHTML = card(dayLabel, t.today) + card("Week", t.week) + card("Month", t.month) +
    `<div class="card" style="grid-column:1/-1"><table class="fc"><tr><td class="m">As of ${esc(fmtDay(t.as_of))}</td><td class="num m">${dayLabel}</td><td class="num m">Week</td><td class="num m">Month</td></tr>` +
    Object.keys(names).map((id) => `<tr><td>${esc(names[id])}</td><td class="num">${tag(t.today?.pct[id], 2, false)}</td><td class="num">${tag(t.week?.pct[id], 2, false)}</td><td class="num">${tag(t.month?.pct[id], 2, false)}</td></tr>`).join("") +
    "</table></div>";
}

const PERIOD_WORDS = { "1W": "week", "1M": "month", "3M": "3 months" };

/* Changes for the selected period, measured between the same two dates for all five. */
function periodChanges(d, range) {
  const t = d?.totals;
  if (!t) return null;
  if (range === "1W") return t.week ? { from: t.week.from_date, to: t.week.to_date, pct: t.week.pct } : null;
  const c = d.charts?.[range];
  if (!c) return null;
  const pct = {};
  for (const [id, pts] of Object.entries(c.series)) {
    const hit = pts.find((p) => p[0] === t.as_of);
    pct[id] = hit ? hit[1] : null;            // no matching date: no data, not a guess
  }
  return { from: c.start_date, to: t.as_of, pct };
}

function summarySentence(rows, range) {
  const ok = rows.filter((r) => r.v != null);
  if (!ok.length) return "No data for this period.";
  const up = ok.filter((r) => r.v > 0).length, down = ok.filter((r) => r.v < 0).length;
  const best = ok[0], worst = ok.at(-1), n = ok.length === 5 ? "five" : String(ok.length);
  const period = range === "1W" ? "Over the week" : range === "1M" ? "Over the last month" : "Over the last 3 months";
  if (down === 0) return `${period}, all ${n} rose. ${best.name} rose most, ${signed(best.v, 1)}.`;
  if (up === 0) return `${period}, all ${n} fell. ${worst.name} fell most, ${signed(worst.v, 1)}.`;
  return `${period}, ${up} rose and ${down} fell. ${best.name} did best (${signed(best.v, 1)}), ${worst.name} worst (${signed(worst.v, 1)}).`;
}

function renderChart(d) {
  if (state.view === "lines" && state.range === "1W") state.range = "1M";
  document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === state.view)));
  document.querySelectorAll("[data-range]").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.range === state.range));
    b.hidden = state.view === "lines" && b.dataset.range === "1W";
  });
  const names = Object.fromEntries((d?.markets || []).map((m) => [m.id, m.short]));
  const fullNames = Object.fromEntries((d?.markets || []).map((m) => [m.id, m.name]));
  const p = periodChanges(d, state.range);
  if (!p) {
    $("chart-summary").textContent = "";
    $("chart").innerHTML = '<p class="nd">No data: this chart needs prices for all five markets.</p>';
    $("legend").innerHTML = ""; $("readout").textContent = ""; $("chart-note").textContent = "";
    return;
  }
  const rows = Object.entries(p.pct).map(([id, v]) => ({ id, name: names[id], v }))
    .sort((a, b) => (b.v ?? -Infinity) - (a.v ?? -Infinity));
  $("chart-summary").textContent = summarySentence(rows, state.range);
  const span = `${fmtDay(p.from)} → ${fmtDay(p.to)}`;

  if (state.view === "bars") {
    $("legend").innerHTML = ""; $("readout").textContent = "";
    const vals = rows.filter((r) => r.v != null).map((r) => r.v);
    const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), range = (hi - lo) || 1;
    const zero = ((0 - lo) / range) * 100;
    $("chart").innerHTML = `<div class="bars" role="list">${rows.map((r) => {
      if (r.v == null) return `<div class="bar-row" role="listitem"><div class="bar-name">${esc(r.name)}</div><div class="bar-track" style="--zero:${zero}%"></div><div class="bar-val nd">no data</div></div>`;
      const left = r.v >= 0 ? zero : ((r.v - lo) / range) * 100, width = (Math.abs(r.v) / range) * 100;
      return `<div class="bar-row" role="listitem" aria-label="${esc(r.name)} ${esc(signed(r.v))}">
        <div class="bar-name">${esc(r.name)}<small>${esc(fullNames[r.id])}</small></div>
        <div class="bar-track" style="--zero:${zero}%"><div class="bar ${cls(r.v)}" style="left:${left}%;width:${Math.max(width, 0.8)}%;--origin:${r.v >= 0 ? "left" : "right"}"></div></div>
        <div class="bar-val ${cls(r.v)}">${signed(r.v)}</div></div>`;
    }).join("")}</div>`;
    $("chart-note").textContent = `Each bar is the change between the same two dates for all five: ${span}. Green rose, red fell.`;
    return;
  }

  const c = d.charts[state.range];
  const lines = Object.entries(c.series).map(([id, pts]) => ({
    id, pts, colour: colour(id), dash: DASHED.has(id),
    dim: state.focus != null && state.focus !== id, bold: state.focus === id,
  }));
  // draw the highlighted line last so it sits on top
  lines.sort((a, b) => (a.bold ? 1 : 0) - (b.bold ? 1 : 0));
  $("legend").innerHTML = rows.map((r) => {
    const l = lines.find((x) => x.id === r.id);
    return `<button type="button" data-focus="${esc(r.id)}" aria-pressed="${state.focus === r.id}" class="${l.dim ? "dimmed" : ""}" style="color:${l.colour}"><i class="${l.dash ? "dash" : ""}"></i>${esc(r.name)} ${r.v == null ? "no data" : signed(r.v, 1)}</button>`;
  }).join("");
  $("legend").querySelectorAll("[data-focus]").forEach((b) => b.addEventListener("click", () => {
    state.focus = state.focus === b.dataset.focus ? null : b.dataset.focus; renderChart(state.data);
  }));
  $("readout").textContent = "Slide across the chart to read each day.";
  $("chart-note").textContent = `All five start at 0% on ${fmtDay(c.start_date, { day: "numeric", month: "short", year: "numeric" })}. Tap a name to highlight its line.`;
  drawChart($("chart"), {
    lines, fmtY: pctAxis,
    onRead: (day, vals) => {
      $("readout").innerHTML = `<b>${esc(fmtDay(day, { weekday: "short", day: "numeric", month: "short" }))}</b>: ` +
        vals.filter(([l]) => !l.dim).map(([l, v]) => `${esc(names[l.id])} ${v == null ? '<span class="nd">no data</span>' : `<span class="${cls(v)}">${signed(v, 1)}</span>`}`).join(" · ");
    },
  });
}

const when = (iso) => fmtDay(londonDayOf(iso), { weekday: "short", day: "numeric", month: "short" });
const headline = (x) => `<li><a href="${safeUrl(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a>
  <span class="m">${esc(x.source)}, ${esc(when(x.published))}</span></li>`;
const sectionNote = (s) => s ? `<p class="m">Updated ${esc(fmtDateTime(s.updated))}${s.kept_from_previous ? " (the latest update couldn't refresh this, so it's the previous version)" : ""}.</p>` : "";

function renderWeekly(d, c) {
  const host = $("weekly"), t = d?.totals?.week;
  const names = Object.fromEntries((d?.markets || []).map((m) => [m.id, m.short]));
  const moved = t
    ? `<p><b>What moved</b> <span class="m">(${esc(fmtDay(t.from_date))} → ${esc(fmtDay(t.to_date))}, matching dates)</span><br>` +
      Object.entries(t.pct).sort((a, b) => b[1] - a[1]).map(([id, v]) => `${esc(names[id])} ${tag(v)}`).join(" · ") + "</p>"
    : '<p><b>What moved:</b> <span class="nd">no data</span></p>';
  if (c?.schema !== 2) {                      // older hand-written file, until the first automatic update
    const why = c?.why?.length ? `<p><b>Why</b></p><ul>${c.why.map((w) => `<li>${esc(w.text)} ${w.sources.map(link).join(", ")}</li>`).join("")}</ul>` : "";
    const coming = c?.coming_up?.length ? `<p><b>Coming up</b></p><ul>${c.coming_up.map((e) => `<li>${esc(fmtDay(e.date, { weekday: "short", day: "numeric", month: "short" }))}: <a href="${safeUrl(e.url)}" target="_blank" rel="noopener">${esc(e.text)}</a></li>`).join("")}</ul>` : "";
    host.innerHTML = moved + why + coming + (c ? `<p class="m">Written by hand on ${esc(fmtDay(c.updated, { day: "numeric", month: "long", year: "numeric" }))}.</p>` : "");
    return;
  }
  const news = c.sections?.news, cal = c.sections?.coming_up;
  const newsHtml = news?.items?.length
    ? `<p><b>In the news</b> <span class="m">(headlines as published)</span></p><ul class="news">${news.items.map(headline).join("")}</ul>${sectionNote(news)}`
    : `<p><b>In the news:</b> <span class="nd">no relevant headlines found</span></p>${sectionNote(news)}`;
  const calHtml = cal ? `<p><b>Coming up</b></p>${cal.items.length
    ? `<ul>${cal.items.map((e) => `<li>${esc(fmtDay(e.date, { weekday: "short", day: "numeric", month: "short" }))}: <a href="${safeUrl(e.url)}" target="_blank" rel="noopener">${esc(e.text)}</a> <span class="m">(${esc(e.source)} calendar)</span></li>`).join("")}</ul>`
    : '<p class="m">No Federal Reserve or Bank of England decisions in the next 45 days.</p>'}${sectionNote(cal)}` : "";
  host.innerHTML = moved + newsHtml + calHtml;
}

function renderDrivers(c) {
  if (c?.schema !== 2) {
    $("drivers").innerHTML = c?.drivers?.length
      ? `<span class="label">News summary · ${esc(fmtDay(c.updated))}</span><ul>${c.drivers.map((x) => `<li><b>${esc(x.title)}:</b> ${esc(x.text)} ${x.sources.map(link).join(", ")}</li>`).join("")}</ul>`
      : '<p class="nd">No commentary yet.</p>';
    return;
  }
  const dr = c.sections?.drivers;
  $("drivers").innerHTML = dr?.topics?.length
    ? `<span class="label">Headlines by topic · last 7 days</span>${dr.topics.map((tp) =>
        `<p><b>${esc(tp.topic)}</b></p><ul class="news">${tp.items.map(headline).join("")}</ul>`).join("")}
       <p class="m">Headlines are quoted from ${esc((dr.sources || []).join(", "))}, with their dates and links. Nothing is rewritten.</p>${sectionNote(dr)}`
    : `<p class="nd">No relevant headlines found.</p>${sectionNote(dr)}`;
}

function renderForecasts(d, c) {
  const f = c?.forecasts, ctx = d?.context || {};
  if (!f?.items?.length) { $("forecasts").innerHTML = '<p class="nd">No forecasts recorded.</p>'; return; }
  const groups = { sp500: "S&P 500 index", gold: "Gold, US$ per ounce" };
  let s = `<span class="label">Opinions</span>`;
  for (const [key, title] of Object.entries(groups)) {
    const items = f.items.filter((i) => i.asset === key);
    if (!items.length) continue;
    const now = ctx[key];
    s += `<p><b>${esc(title)}</b><br><span class="m">${now?.value != null
      ? `Now ${num(now.value)} (${esc(now.label)}, ${esc(fmtDay(now.date))})` : "Current level: no data"}</span></p>`;
    s += `<table class="fc">${items.map((i) => `<tr><td><a href="${safeUrl(i.url)}" target="_blank" rel="noopener">${esc(i.bank)}</a><br><span class="m">${esc(i.horizon)} · published ${esc(i.published)}</span></td><td class="num">${num(i.value, 0)}</td></tr>`).join("")}</table>`;
  }
  $("forecasts").innerHTML = s + `<p class="m">${esc(f.note)}</p>`;
}

function renderNotes(d) {
  $("notes").innerHTML = `<b>Overlap</b><ul>${(d?.notes || []).map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;
  $("footer").innerHTML = d
    ? `Prices: ${d.sources.map((s) => `<a href="${safeUrl(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>`).join(", ")}. ` +
      "ETF prices are delayed. Funds are priced once a day. Missing prices are shown as “no data”, never estimated. No holdings, balances or buy/sell signals. Not advice." +
      (isIOS() && !isStandalone() ? "<br><br>To install on your iPhone: tap Share, then “Add to Home Screen”." : "")
    : "";
}

const isStandalone = () => navigator.standalone === true || (typeof matchMedia === "function" && matchMedia("(display-mode: standalone)").matches);
const isIOS = () => /iPhone|iPad|iPod/.test(navigator.userAgent);

function render() {
  const d = state.data, c = state.commentary;
  renderHeader(d);
  renderWarnings(d);
  if (typeof renderPortfolio === "function") renderPortfolio(d);
  renderTiles(d);
  renderTotals(d);
  renderChart(d);
  renderWeekly(d, c);
  renderDrivers(c);
  renderForecasts(d, c);
  renderNotes(d);
  state.firstPaint = false;
}

/* ---------- opening animation ---------- */
const splash = (() => {
  const el = $("splash");
  if (!el) return { done() {} };
  let seen = false;
  try { seen = sessionStorage.getItem("mw-splash") === "1"; sessionStorage.setItem("mw-splash", "1"); } catch (e) { /* storage blocked */ }
  if (reduced() || seen) { el.remove(); return { done() {} }; }
  document.body.classList.add("splashing");
  $("splash-date").textContent = fmtDay(londonToday(), { weekday: "long", day: "numeric", month: "long" });
  const t0 = performance.now(); let closed = false;
  const close = () => {
    if (closed) return; closed = true;
    el.classList.add("done");
    document.body.classList.remove("splashing");
    setTimeout(() => el.remove(), 500);
  };
  setTimeout(close, 4000);                               // never hold the app back for long
  return { done() { setTimeout(close, Math.max(0, 1600 - (performance.now() - t0))); } };
})();

/* ---------- wiring ---------- */
const isDark = () => document.documentElement.dataset.theme !== "light";
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#0a0b0f" : "#f5f2ec");
}
(function initTheme() {
  let dark = true;
  try { dark = localStorage.getItem("theme") !== "lt"; } catch (e) { /* storage blocked */ }
  setTheme(dark);
  $("theme").addEventListener("click", () => {
    const next = !isDark();
    setTheme(next);
    try { localStorage.setItem("theme", next ? "dk" : "lt"); } catch (e) { /* storage blocked */ }
  });
})();

document.querySelectorAll("[data-range]").forEach((b) => b.addEventListener("click", () => { state.range = b.dataset.range; renderChart(state.data); }));
document.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => { state.view = b.dataset.view; renderChart(state.data); }));
$("refresh").addEventListener("click", () => load(true));
window.addEventListener("online", () => load());
window.addEventListener("offline", () => { state.status = "Offline: showing the last saved prices."; renderHeader(state.data); });
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => { /* offline mode unavailable */ }));
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && Date.now() - state.lastLoad > 60000) load();
});
setInterval(() => { if (document.visibilityState === "visible") load(); }, AUTO_REFRESH_MS);
load();
