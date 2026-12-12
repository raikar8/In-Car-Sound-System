import {
  api, el, svg, clear, connect, showTip, hideTip, fmtDb, fmtHz, frame, xAxis, yAxis, barPath,
  divergingColor, Smoother, TYPE_GROUPS, POSITION_GROUPS, positionOf, mountTransport, ledMeter, setLed, TUNE_LABEL, paintRanges,
} from "/common.js";

const $ = (id) => document.getElementById(id);
const MID = (f) => f >= 300 && f <= 3000;
const TUNE_SERIES = {
  calibrated: { label: "B · Calibrated", color: "--series-1" },
  default: { label: "A · Safe default", color: "--series-2" },
  manual: { label: "C · Your tune", color: "--series-3" },
};
const TUNE_ORDER = ["calibrated", "default", "manual"];

let S = null, ST = null, R = null, E = null;   // state, static analysis, fine response, EQ view
let live = null, connected = false;
let pin = localStorage.getItem("ics-monitor-seat") || "follow";
let groupBy = "type";
let eqSlot = null;
let M = null, mapBand = 5, mapTune = null, mapSlot = "", mapTimer = null, mapReq = 0;
const smooth = new Smoother(0.35);
const transport = mountTransport(document.getElementById("transport"), "monitor", { reload: () => loadAll() });
const meterEls = new Map();

const seat = () => (pin !== "follow" && S && S.seats.some((s) => s.name === pin) ? pin : S?.settings.seat);
const mean = (a) => a.reduce((x, y) => x + y, 0) / Math.max(a.length, 1);
const relTo = (vals, bands) => { const m = mean(vals.filter((_, i) => MID(bands[i]))); return vals.map((v) => v - m); };

async function loadAll() {
  [S, ST, R, E] = await Promise.all([api("/api/state"), api("/api/static"), api("/api/response"), api("/api/eq")]);
  smooth.reset();
  renderAll();
  loadMap();
}

// ---- spatial map ------------------------------------------------------------------------------------
function mapBands() { const s = S && ST && Object.values(ST)[0]; return s ? s.bands_hz : []; }

function loadMap() {
  clearTimeout(mapTimer);
  mapTimer = setTimeout(async () => {
    const bands = mapBands();
    if (!bands.length || S.settings.tune === "hidden") return;   // blind test: nothing to show
    const id = ++mapReq;
    $("mapSvg").style.opacity = 0.5;                 // hold the previous render while loading
    const q = new URLSearchParams({ band: bands[mapBand], tune: mapTune || S.settings.tune, slot: mapSlot });
    try {
      const m = await api(`/api/map?${q}`);
      if (id !== mapReq) return;
      M = m;
      renderMap();
    } finally {
      if (id === mapReq) $("mapSvg").style.opacity = 1;
    }
  }, 120);
}

function renderMapControls() {
  const bands = mapBands();
  if (!bands.length) return;
  $("mapBandOut").textContent = `${fmtHz(bands[mapBand])} Hz`;
  const tl = TUNE_LABEL;
  const t = clear($("mapTune"));
  for (const x of S.tunes) t.append(el("option", { value: x, text: tl[x] || x }));
  t.value = mapTune || (S.settings.tune === "hidden" ? "calibrated" : S.settings.tune);
  const sl = clear($("mapSlot"));
  sl.append(el("option", { value: "", text: "All playing" }));
  for (const o of S.slots.filter((x) => x.playing)) sl.append(el("option", { value: o.id, text: `${o.id} only · ${o.module.kind}` }));
  sl.value = mapSlot;
  $("mapBand").value = mapBand;
  paintRanges();
}

function renderMap() {
  renderMapControls();
  const node = $("mapSvg");
  clear(node);
  const facts = clear($("mapFacts"));
  if (!M || M.empty || !M.xs) {
    const w = node.clientWidth || 400;
    node.setAttribute("viewBox", `0 0 ${w} 200`);
    svg("text", { x: w / 2, y: 100, "text-anchor": "middle", class: "tick", text: M?.note || "No map" }, node);
    return;
  }
  const W = node.clientWidth || 420, H = node.clientHeight || 520, pad = 22;
  node.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const xs = M.xs, ys = M.ys;
  const dx = xs[1] - xs[0], dy = ys[1] - ys[0];
  const spanX = xs[xs.length - 1] - xs[0] + dx, spanY = ys[ys.length - 1] - ys[0] + dy;
  const k = Math.min((W - 2 * pad) / spanY, (H - 2 * pad - 14) / spanX);
  const ox = (W - spanY * k) / 2, oy = pad + 14;
  const P = (x, y) => [ox + (y - ys[0] + dy / 2) * k, oy + (xs[xs.length - 1] + dx / 2 - x) * k];
  const cw = dy * k + 0.6, ch = dx * k + 0.6;            // slight overlap: no hairline seams
  const g = svg("g", {}, node);
  for (let i = 0; i < xs.length; i++) {
    for (let j = 0; j < ys.length; j++) {
      const [px, py] = P(xs[i], ys[j]);
      svg("rect", { x: px - dy * k / 2, y: py - dx * k / 2, width: cw, height: ch, fill: divergingColor(M.db[i][j], 12) }, g);
    }
  }
  const [bx, by] = P(xs[xs.length - 1] + dx / 2, ys[0] - dy / 2);
  svg("rect", { x: bx, y: by, width: spanY * k, height: spanX * k, rx: 6, fill: "none", stroke: "var(--axis)", "stroke-width": 1 }, node);
  svg("text", { x: ox + spanY * k / 2, y: oy - 6, "text-anchor": "middle", class: "tick", text: "front ↑" }, node);

  // Speakers (only those inside the slice's view: projected from above), then seats.
  for (const sl of S.slots.filter((x) => x.playing && x.pos)) {
    const [sx, sy] = P(sl.pos[0], sl.pos[1]);
    const on = !M.slot || M.slot === sl.id;
    const color = (TYPE_GROUPS.find((t) => t.key === sl.module.kind) || TYPE_GROUPS[4]).color;
    svg("circle", { cx: sx, cy: sy, r: on ? 5 : 3.5, fill: on ? `var(${color})` : "var(--surface-1)", stroke: on ? "var(--surface-1)" : "var(--axis)", "stroke-width": 2 }, node);
  }
  for (const s of S.seats) {
    const [ex, ey] = P(s.ear[0], s.ear[1]);
    svg("circle", { cx: ex, cy: ey, r: 7, fill: "none", stroke: "var(--text-primary)", "stroke-width": 2 }, node);
    const v = M.seats[s.name];
    const label = svg("text", { x: ex, y: ey - 12, "text-anchor": "middle", "font-size": 12, fill: "var(--text-primary)",
      stroke: "var(--surface-1)", "stroke-width": 3, "paint-order": "stroke", text: `${s.name} ${fmtDb(v)} dB` }, node);
    label.style.fontWeight = s.name === seat() ? 600 : 400;
  }
  const hit = svg("rect", { x: bx, y: by, width: spanY * k, height: spanX * k, fill: "transparent", tabindex: 0 }, node);
  hit.addEventListener("pointermove", (e) => {
    const r = node.getBoundingClientRect();
    const px = (e.clientX - r.left) * (W / r.width), py = (e.clientY - r.top) * (H / r.height);
    const y = ys[0] - dy / 2 + (px - ox) / k, x = xs[xs.length - 1] + dx / 2 - (py - oy) / k;
    const i = Math.max(0, Math.min(xs.length - 1, Math.round((x - xs[0]) / dx)));
    const j = Math.max(0, Math.min(ys.length - 1, Math.round((y - ys[0]) / dy)));
    showTip(e, `${fmtHz(M.bandHz)} Hz · ${xs[i].toFixed(2)} m fwd, ${ys[j].toFixed(2)} m ${ys[j] >= 0 ? "right" : "left"}`,
      [{ value: `${fmtDb(M.db[i][j])} dB`, name: "vs cabin average" }]);
  });
  hit.addEventListener("pointerleave", hideTip);

  const sc = clear($("mapScale"));
  sc.append(el("div", { class: "ends" },
    el("span", { class: "bar", style: `background:linear-gradient(180deg, ${divergingColor(12, 12)}, ${divergingColor(0, 12)}, ${divergingColor(-12, 12)})` }),
    el("span", { class: "labels" }, el("span", { text: "+12 dB louder" }), el("span", { text: "0 = cabin average" }), el("span", { text: "−12 dB quieter" }))));
  const dl = el("dl");
  const add = (a, b) => dl.append(el("dt", { text: a }), el("dd", { text: b }));
  add("Band", `${fmtHz(M.bandHz)} Hz (1/3 oct)`);
  add("Wavelength", `${(343 / M.bandHz).toFixed(M.bandHz < 1000 ? 2 : 3)} m`);
  add("Physics", M.regime);
  add("Spread", `${M.spreadDb} dB (5–95%)`);
  add("Height", `${M.earZ} m (ears)`);
  add("Source", `${M.channels.join(" + ")} · preset ${M.preset}`);
  facts.append(dl);
  $("mapSub").textContent = `Top view at ear height · ${M.slot ? M.slot + " alone" : "all playing speakers"} · dB relative to the cabin average · predicted by the cabin model`;
}

function renderAll() {
  if (!S) return;
  transport.update(S);
  transport.live(live, connected);
  renderSeatPick();
  renderTiles();
  renderLive();
  renderResponses();
  renderEq();
  renderHeat();
  renderArrivals();
  renderMeters();
  renderProtection();
  renderVeil();
  if (M) renderMap();
}

// ---- header -------------------------------------------------------------------------------------
function renderSeatPick() {
  const box = clear($("seatPick"));
  const items = [{ v: "follow", label: `Follow listening seat (${S.settings.seat})` }, ...S.seats.map((s) => ({ v: s.name, label: s.name }))];
  for (const it of items) {
    box.append(el("button", { type: "button", role: "radio", "aria-pressed": String(pin === it.v), "aria-checked": String(pin === it.v), text: it.label,
      onclick: () => { pin = it.v; localStorage.setItem("ics-monitor-seat", pin); smooth.reset(); renderAll(); } }));
  }
}

function statusOf(dev) {
  if (dev <= 1.5) return { icon: "✓", label: "Good", color: "--good" };
  if (dev <= 3) return { icon: "▲", label: "Fair", color: "--warning" };
  return { icon: "■", label: "Needs work", color: "--serious" };
}

function tile(label, value, note, status) {
  return el("div", { class: "tile" }, el("div", { class: "t-label", text: label }), el("div", { class: "t-value", text: value }),
    note || status ? el("div", { class: "t-note" },
      status ? el("span", { style: `color:var(${status.color})`, text: status.icon + " ", "aria-hidden": "true" }) : null,
      status ? status.label + (note ? " · " : "") : "", note || "") : null);
}

function renderTiles() {
  const s = seat();
  $("seatTitle").textContent = s === S.settings.seat ? `${s} · you are listening here 🎧` : `${s} · watching (you listen from ${S.settings.seat})`;
  $("seatSub").textContent = `Preset ${S.settings.preset} focuses on ${S.presetSeats[S.settings.preset]?.join(", ")}`;
  const box = clear($("tiles"));
  const v = ST?.[s];
  if (v) box.append(tile("Deviation from target", `${v.deviation_rms_db.toFixed(1)} dB`, "RMS, 40 Hz–12.5 kHz", statusOf(v.deviation_rms_db)));
  const lvl = R?.tunes?.[S.settings.tune]?.levelDb?.[s];
  if (lvl !== undefined) box.append(tile("Level vs loudest seat", `${fmtDb(lvl)} dB`, lvl > -3 ? "balanced" : "quieter here"));
  const prec = v?.arrivals.filter((a) => a.precedence).map((a) => a.slot) || [];
  if (prec.length) box.append(tile("Image comes from", prec.slice(0, 2).join(" + "), "first loud arrivals"));
  if (live) {
    const ear = Math.max(...live.ears);
    box.append(tile("Headphone peak", `${fmtDb(ear)} dBFS`, null, ear > -1 ? { icon: "■", label: "Limiting", color: "--critical" } : { icon: "✓", label: "Clean", color: "--good" }));
  }
}

// ---- live charts ---------------------------------------------------------------------------------
function groupsFor(slot) {
  const sl = S.slots.find((x) => x.id === slot);
  if (!sl || !sl.module) return null;
  return groupBy === "type" ? sl.module.kind : positionOf(sl.group);
}

function renderLive() {
  const s = seat();
  const bands = ST?.[s]?.bands_hz;
  if (!bands) return;
  const lv = live?.seats?.[s];
  const total = lv ? smooth.db(`t:${s}`, lv.total) : null;
  const hasSignal = total && Math.max(...total) > -150;
  renderSpectrum(bands, hasSignal ? total : null, ST[s].target_db);
  const contrib = {};
  if (lv && hasSignal) for (const [slot, arr] of Object.entries(lv.contributions)) contrib[slot] = smooth.db(`c:${s}:${slot}`, arr);
  renderMix(bands, hasSignal ? contrib : null);
  renderSum(bands, hasSignal ? smooth.db(`s:${s}`, lv.summation) : null);
  renderTable(bands, hasSignal ? total : null, ST[s].target_db, hasSignal ? smooth.db(`s2:${s}`, lv.summation) : null, contrib);
}

function noSignal(node, f) {
  svg("text", { x: f.left + f.pw / 2, y: f.top + f.ph / 2, "text-anchor": "middle", class: "tick", text: "No signal · choose a source in the control window" }, node);
}

function renderSpectrum(bands, total, target) {
  const node = $("specSvg");
  const f = frame(node, bands);
  const lo = -30, hi = 15;
  const y = (v) => f.top + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * f.ph;
  yAxis(node, f, y, [-30, -20, -10, 0, 10]);
  xAxis(node, f, bands);
  const tgt = relTo(target, bands);
  const bandPts = tgt.map((v, i) => `${f.x(i)},${y(v + 3)}`).concat(tgt.map((v, i) => `${f.x(i)},${y(v - 3)}`).reverse());
  svg("polygon", { points: bandPts.join(" "), fill: "var(--text-secondary)", opacity: 0.10 }, node);
  svg("polyline", { points: tgt.map((v, i) => `${f.x(i)},${y(v)}`).join(" "), fill: "none", stroke: "var(--text-secondary)", "stroke-width": 1.5, "stroke-linejoin": "round" }, node);
  const legend = clear($("specLegend"));
  legend.append(el("span", {}, el("span", { class: "key-line", style: "background:var(--series-1)" }), "Live at this seat"),
    el("span", {}, el("span", { class: "key-line", style: "background:var(--text-secondary)" }), "Target ±3 dB"));
  if (!total) { noSignal(node, f); return; }
  const rel = relTo(total, bands);
  svg("polyline", { points: rel.map((v, i) => `${f.x(i)},${y(v)}`).join(" "), fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, node);
  const src = S.settings.source;
  if (src.kind === "file") svg("text", { x: f.w - f.right, y: f.top + 10, "text-anchor": "end", class: "tick", text: "music: the curve follows the music" }, node);
  crosshair(node, f, bands.length, (i) => [`${fmtHz(bands[i])} Hz`, [
    { value: `${fmtDb(rel[i])} dB`, name: "live", color: "--series-1" },
    { value: `${fmtDb(tgt[i])} dB`, name: "target", color: "--text-secondary" },
    { value: `${fmtDb(rel[i] - tgt[i])} dB`, name: "deviation" },
  ]], (i) => [rel[i], tgt[i]].map(y));
}

function crosshair(node, f, n, rowsAt, dotsAt) {
  const g = svg("g", {}, node);
  const line = svg("line", { y1: f.top, y2: f.top + f.ph, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" }, g);
  const hit = svg("rect", { x: f.left, y: f.top, width: f.pw, height: f.ph, fill: "transparent", tabindex: 0 }, node);
  const at = (evt) => {
    const r = node.getBoundingClientRect();
    const px = (evt.clientX - r.left) * (f.w / r.width);
    return Math.max(0, Math.min(n - 1, Math.floor((px - f.left) / f.bw)));
  };
  const show = (evt, i) => {
    line.setAttribute("x1", f.x(i)); line.setAttribute("x2", f.x(i)); line.setAttribute("visibility", "visible");
    const [head, rows] = rowsAt(i);
    showTip(evt, head, rows);
  };
  hit.addEventListener("pointermove", (e) => show(e, at(e)));
  hit.addEventListener("pointerleave", () => { line.setAttribute("visibility", "hidden"); hideTip(); });
}

function renderMix(bands, contrib) {
  const node = $("mixSvg");
  const f = frame(node, bands);
  const y = (p) => f.top + (1 - p) * f.ph;
  yAxis(node, f, y, [0, 0.5, 1].map((v) => v), "share");
  node.querySelectorAll(".axis text").forEach((t) => { if (/^[01](\.5)?$/.test(t.textContent)) t.textContent = `${Math.round(+t.textContent * 100)}%`; });
  xAxis(node, f, bands);
  const defs = groupBy === "type" ? TYPE_GROUPS : POSITION_GROUPS;
  const legend = clear($("mixLegend"));
  if (!contrib) { noSignal(node, f); return; }
  const present = new Set(Object.keys(contrib).map(groupsFor).filter(Boolean));
  for (const d of defs) if (present.has(d.key)) legend.append(el("span", {}, el("span", { class: "key-rect", style: `background:var(${d.color})` }), d.label));
  const colW = Math.min(f.bw - 2, 24);
  bands.forEach((b, i) => {
    const pow = {};
    for (const [slot, arr] of Object.entries(contrib)) {
      const k = groupsFor(slot);
      if (k) pow[k] = (pow[k] || 0) + 10 ** (arr[i] / 10);
    }
    const sum = Object.values(pow).reduce((a, c) => a + c, 0);
    if (sum <= 0) return;
    let acc = 0;
    const x = f.x(i) - colW / 2;
    const segs = defs.filter((d) => pow[d.key] / sum > 0.002);
    segs.forEach((d, k) => {
      const share = pow[d.key] / sum;
      const y0 = y(acc), y1 = y(acc + share);
      acc += share;
      const gap = k < segs.length - 1 ? 2 : 0;           // 2px surface gap between stacked segments
      const top = y1 + gap / 2, bot = y0 - (k > 0 ? 1 : 0);
      if (bot - top < 0.5) return;
      const d0 = k === segs.length - 1 ? barPath(x, bot, top, colW) : `M${x},${top} H${x + colW} V${bot} H${x} Z`;
      svg("path", { d: d0, fill: `var(${d.color})` }, node);
    });
    const hit = svg("rect", { x: f.left + i * f.bw, y: f.top, width: f.bw, height: f.ph, fill: "transparent", tabindex: 0 }, node);
    const rows = defs.filter((d) => pow[d.key]).map((d) => ({ value: `${Math.round((pow[d.key] / sum) * 100)}%`, name: `${d.label} · ${fmtDb(10 * Math.log10(pow[d.key]))} dB`, color: d.color, key: "rect" }));
    hit.addEventListener("pointermove", (e) => showTip(e, `${fmtHz(b)} Hz`, rows));
    hit.addEventListener("pointerleave", hideTip);
  });
}

function renderSum(bands, sum) {
  const node = $("sumSvg");
  const f = frame(node, bands);
  const lo = -12, hi = 6;
  const y = (v) => f.top + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * f.ph;
  yAxis(node, f, y, [-12, -6, 0, 6]);
  xAxis(node, f, bands);
  svg("line", { x1: f.left, x2: f.w - f.right, y1: y(0), y2: y(0), class: "baseline" }, node);
  if (!sum) { noSignal(node, f); return; }
  const colW = Math.min(f.bw - 2, 24);
  bands.forEach((b, i) => {
    const v = sum[i];
    const d = barPath(f.x(i) - colW / 2, y(0), y(v), colW);
    // Colour carries the sign; a floor keeps small values visible (the bar length carries the size).
    if (d) svg("path", { d, fill: divergingColor(Math.sign(v) * Math.max(Math.abs(v), 4.5), 6) }, node);
    const hit = svg("rect", { x: f.left + i * f.bw, y: f.top, width: f.bw, height: f.ph, fill: "transparent", tabindex: 0 }, node);
    const verdict = v < -3 ? "cancelling: check delay or polarity" : v < -1 ? "slight cancellation" : v > 1 ? "adding in phase" : "independent (power sum)";
    hit.addEventListener("pointermove", (e) => showTip(e, `${fmtHz(b)} Hz`, [{ value: `${fmtDb(v)} dB`, name: verdict }]));
    hit.addEventListener("pointerleave", hideTip);
  });
}

function renderTable(bands, total, target, sum, contrib) {
  const box = clear($("seatTable"));
  const t = el("table");
  t.append(el("tr", {}, ...["Band Hz", "Live dB", "Target dB", "Deviation", "Summation", "Loudest speaker"].map((h) => el("th", { text: h }))));
  const rel = total ? relTo(total, bands) : null, tgt = relTo(target, bands);
  bands.forEach((b, i) => {
    let top = "–";
    if (contrib && Object.keys(contrib).length) top = Object.entries(contrib).sort((a, c) => c[1][i] - a[1][i])[0][0];
    t.append(el("tr", {}, el("td", { text: fmtHz(b) }), el("td", { text: rel ? fmtDb(rel[i]) : "–" }), el("td", { text: fmtDb(tgt[i]) }),
      el("td", { text: rel ? fmtDb(rel[i] - tgt[i]) : "–" }), el("td", { text: sum ? fmtDb(sum[i]) : "–" }), el("td", { text: top })));
  });
  box.append(t);
}

// ---- log-frequency plots (fine response, EQ) -----------------------------------------------------
function logFrame(node, { left = 36, right = 6, top = 6, bottom = 20 } = {}) {
  const w = node.clientWidth || 300, h = node.clientHeight || 150;
  node.setAttribute("viewBox", `0 0 ${w} ${h}`);
  clear(node);
  const pw = w - left - right, ph = h - top - bottom;
  const x = (fr) => left + (Math.log10(fr) - Math.log10(20)) / 3 * pw;
  return { w, h, left, right, top, bottom, pw, ph, x };
}

function logAxes(node, f, y, ticks, xticks = [50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
  const axis = svg("g", { class: "axis" }, node);
  for (const t of ticks) {
    svg("line", { x1: f.left, x2: f.w - f.right, y1: y(t), y2: y(t), class: "gridline" }, axis);
    svg("text", { x: f.left - 5, y: y(t) + 4, "text-anchor": "end", text: `${t}` }, axis);
  }
  for (const t of xticks) svg("text", { x: f.x(t), y: f.h - 5, "text-anchor": "middle", text: fmtHz(t) }, axis);
}

function logCrosshair(node, f, freqs, rowsAt) {
  const line = svg("line", { y1: f.top, y2: f.top + f.ph, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" }, node);
  const hit = svg("rect", { x: f.left, y: f.top, width: f.pw, height: f.ph, fill: "transparent", tabindex: 0 }, node);
  hit.addEventListener("pointermove", (e) => {
    const r = node.getBoundingClientRect();
    const px = (e.clientX - r.left) * (f.w / r.width);
    const fr = 10 ** (Math.log10(20) + (px - f.left) / f.pw * 3);
    let i = 0, best = Infinity;
    freqs.forEach((q, k) => { const d = Math.abs(Math.log(q / fr)); if (d < best) { best = d; i = k; } });
    line.setAttribute("x1", f.x(freqs[i])); line.setAttribute("x2", f.x(freqs[i])); line.setAttribute("visibility", "visible");
    showTip(e, `${fmtHz(Math.round(freqs[i]))} Hz`, rowsAt(i));
  });
  hit.addEventListener("pointerleave", () => { line.setAttribute("visibility", "hidden"); hideTip(); });
}

const path = (freqs, vals, f, y) => vals.map((v, i) => `${i ? "L" : "M"}${f.x(freqs[i]).toFixed(1)},${y(v).toFixed(1)}`).join("");

function renderResponses() {
  const grid = clear($("frGrid"));
  const legend = clear($("frLegend"));
  if (!R?.tunes) return;
  const tunes = TUNE_ORDER.filter((t) => R.tunes[t]);
  for (const t of tunes) legend.append(el("span", {}, el("span", { class: "key-line", style: `background:var(${TUNE_SERIES[t].color})` }), TUNE_SERIES[t].label));
  legend.append(el("span", {}, el("span", { class: "key-line", style: "background:var(--text-secondary)" }), "Target ±3 dB"));
  $("frSub").textContent = `Predicted with pink noise on ${R.channels.join(" + ")} · preset ${R.preset} · 1/12-octave smoothing · 0 dB = average of 300 Hz–3 kHz`;
  const any = R.tunes[tunes[0]];
  for (const s of S.seats) {
    const lvl = R.tunes[S.settings.tune]?.levelDb?.[s.name] ?? any.levelDb[s.name];
    const box = el("div", { class: "sm" + (s.name === seat() ? " current" : "") },
      el("div", { class: "sm-title" }, s.name, el("span", { text: `${fmtDb(lvl)} dB` })));
    const node = svg("svg", { role: "img", "aria-label": `Frequency response at ${s.name}` });
    box.append(node);
    grid.append(box);
    requestAnimationFrame(() => drawResponse(node, s.name, tunes));
  }
}

function drawResponse(node, seatName, tunes) {
  const f = logFrame(node);
  const lo = -25, hi = 15;
  const y = (v) => f.top + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * f.ph;
  logAxes(node, f, y, [-20, -10, 0, 10], [100, 1000, 10000]);
  const any = R.tunes[tunes[0]];
  const fr = any.freqs, tg = any.target;
  const band = tg.map((v, i) => `${f.x(fr[i]).toFixed(1)},${y(v + 3).toFixed(1)}`).concat(tg.map((v, i) => `${f.x(fr[i]).toFixed(1)},${y(v - 3).toFixed(1)}`).reverse());
  svg("polygon", { points: band.join(" "), fill: "var(--text-secondary)", opacity: 0.10 }, node);
  svg("path", { d: path(fr, tg, f, y), fill: "none", stroke: "var(--text-secondary)", "stroke-width": 1.25 }, node);
  for (const t of [...tunes].reverse()) {
    svg("path", { d: path(fr, R.tunes[t].seats[seatName], f, y), fill: "none", stroke: `var(${TUNE_SERIES[t].color})`, "stroke-width": t === S.settings.tune ? 2 : 1.25, "stroke-linejoin": "round", opacity: t === S.settings.tune ? 1 : 0.8 }, node);
  }
  logCrosshair(node, f, fr, (i) => [
    ...tunes.map((t) => ({ value: `${fmtDb(R.tunes[t].seats[seatName][i])} dB`, name: TUNE_SERIES[t].label, color: TUNE_SERIES[t].color })),
    { value: `${fmtDb(tg[i])} dB`, name: "target", color: "--text-secondary" },
  ]);
}

function renderEq() {
  if (!E?.outputs) return;
  const pick = $("eqOut");
  if (!E.outputs.some((o) => o.slot === eqSlot)) eqSlot = E.outputs[0]?.slot;
  clear(pick);
  for (const o of E.outputs) pick.append(el("option", { value: o.slot, text: `${o.slot} · ${o.kind} · ${o.group}` }));
  pick.value = eqSlot;
  const o = E.outputs.find((x) => x.slot === eqSlot);
  const node = $("eqSvg");
  const f = logFrame(node, { left: 40, right: 8, top: 8, bottom: 22 });
  const lo = -36, hi = 12;
  const y = (v) => f.top + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * f.ph;
  logAxes(node, f, y, [-30, -20, -10, 0, 10]);
  const series = [
    { key: "total", label: "Total (with level trim and tone)", color: "--series-1", w: 2 },
    { key: "crossover", label: "Crossover", color: "--series-2", w: 1.5 },
    { key: "eq", label: "EQ (auto + yours)", color: "--series-3", w: 1.5 },
  ];
  const legend = clear($("eqLegend"));
  for (const s of series) legend.append(el("span", {}, el("span", { class: "key-line", style: `background:var(${s.color})` }), s.label));
  if (!o) return;
  for (const s of [...series].reverse()) svg("path", { d: path(E.freqs, o[s.key], f, y), fill: "none", stroke: `var(${s.color})`, "stroke-width": s.w, "stroke-linejoin": "round" }, node);
  logCrosshair(node, f, E.freqs, (i) => series.map((s) => ({ value: `${fmtDb(o[s.key][i])} dB`, name: s.label, color: s.color })));
  const manual = o.filters.filter((x) => x.role === "manual-eq").length;
  const auto = o.filters.filter((x) => x.role === "cabin-eq").length;
  $("eqSub").textContent = `${o.model} · tune ${E.tune} · preset ${E.preset} · electrical response of the processing, not the sound in the car`;
  clear($("eqFacts")).append(`Level ${fmtDb(o.gainDb)} dB · delay ${o.delayMs.toFixed(2)} ms (${(o.delayMs * 34.3).toFixed(0)} cm) · polarity ${o.polarity > 0 ? "normal" : "inverted"} · ${auto} automatic + ${manual} manual EQ filters`);
}

function renderHeat() {
  const node = $("heatSvg");
  if (!ST) return;
  const seats = S.seats.map((s) => s.name).filter((s) => ST[s]);
  const bands = ST[seats[0]].bands_hz;
  const f = frame(node, bands, { left: 78, right: 22, top: 4, bottom: 20 });
  const rh = f.ph / seats.length;
  xAxis(node, f, bands);
  seats.forEach((s, r) => {
    const v = ST[s];
    svg("text", { x: f.left - 6, y: f.top + r * rh + rh / 2 + 4, "text-anchor": "end", class: "tick", text: s + (s === seat() ? " ◂" : "") }, node);
    bands.forEach((b, i) => {
      const inRange = b >= 40 && b <= 12500;
      const dev = v.total_db[i] - v.target_db[i];
      const cell = svg("rect", { x: f.left + i * f.bw + 1, y: f.top + r * rh + 1, width: Math.max(f.bw - 2, 1), height: rh - 2, rx: 2,
        fill: inRange ? divergingColor(dev, 6) : "var(--grid)", tabindex: 0 }, node);
      cell.addEventListener("pointermove", (e) => showTip(e, `${s} · ${fmtHz(b)} Hz`, [{ value: `${fmtDb(dev)} dB`, name: dev > 0 ? "above target" : "below target" }]));
      cell.addEventListener("pointerleave", hideTip);
    });
  });
  const sc = clear($("heatScale"));
  sc.append(el("span", { text: "−6 dB too quiet" }),
    el("span", { class: "bar", style: `background:linear-gradient(90deg, ${divergingColor(-6)}, ${divergingColor(0)}, ${divergingColor(6)})` }),
    el("span", { text: "+6 dB too loud" }));
}

function renderArrivals() {
  const box = clear($("arrivals"));
  const v = ST?.[seat()];
  if (!v) return;
  const t = el("table");
  t.append(el("tr", {}, ...["Speaker", "Delay", "Level", ""].map((h) => el("th", { text: h }))));
  for (const a of v.arrivals.slice(0, 10)) {
    const sl = S.slots.find((x) => x.id === a.slot);
    const kind = sl?.module?.kind;
    const color = (TYPE_GROUPS.find((g) => g.key === kind) || TYPE_GROUPS[4]).color;
    t.append(el("tr", {}, el("td", {}, el("span", { class: "key-dot", style: `background:var(${color});margin-right:6px` }), a.slot),
      el("td", { text: `${a.relMs.toFixed(2)} ms` }), el("td", { text: `${a.levelDb.toFixed(1)} dB` }),
      el("td", { text: a.precedence ? "◆ image" : "", title: a.precedence ? "Arrives within 1 ms of the first and is loud: it decides where you hear the sound" : "" })));
  }
  box.append(t);
}

function renderMeters() {
  const box = $("meters");
  if (!live) return;
  const muted = new Set(S.settings.mutedOutputs), solo = new Set(S.settings.solo);
  const slots = Object.keys(live.meters).sort();
  if (box.dataset.slots !== slots.join(",")) {
    clear(box);
    meterEls.clear();
    for (const slot of slots) {
      const name = el("span", { text: slot });
      const bar = ledMeter(`${slot} level`);
      const val = el("span", { class: "meter-val" });
      const clip = el("span", { class: "clip", title: "Clip (latched until reload)" });
      box.append(name, bar, val, clip);
      meterEls.set(slot, { name, bar, val, clip });
    }
    box.dataset.slots = slots.join(",");
  }
  for (const slot of slots) {
    const m = live.meters[slot], e = meterEls.get(slot);
    e.name.className = muted.has(slot) || (solo.size && !solo.has(slot)) ? "muted-row" : "";
    setLed(e.bar, m.rms, m.peak);
    e.val.textContent = m.peak < -120 ? "silent" : `${fmtDb(m.peak)} dBFS`;
    e.clip.classList.toggle("on", m.clips > 0);
  }
}

// ---- events ---------------------------------------------------------------------------------------
$("groupBy").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  groupBy = b.dataset.v;
  $("groupBy").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  renderLive();
});
$("eqOut").addEventListener("change", (e) => { eqSlot = e.target.value; renderEq(); });
$("mapBand").addEventListener("input", (e) => { mapBand = +e.target.value; $("mapBandOut").textContent = `${fmtHz(mapBands()[mapBand])} Hz`; loadMap(); });
$("mapTune").addEventListener("change", (e) => { mapTune = e.target.value; loadMap(); });
$("mapSlot").addEventListener("change", (e) => { mapSlot = e.target.value; loadMap(); });
let resizeTimer;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(renderAll, 120); });
window.addEventListener("themechange", renderAll);
document.addEventListener("keydown", (e) => {
  if (e.target.matches("input, select, textarea") || !mapBands().length) return;
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    mapBand = Math.max(0, Math.min(30, mapBand + (e.key === "ArrowRight" ? 1 : -1)));
    $("mapBand").value = mapBand;
    $("mapBand").dispatchEvent(new Event("input", { bubbles: true }));
    e.preventDefault();
  }
});

// ---- gain staging and protection ----------------------------------------------------------------------
const status = (v, warn, crit) => (v >= crit ? "var(--critical)" : v >= warn ? "var(--warning)" : "var(--good)");

function renderProtection() {
  const h = S.headroom;
  $("gainSummary").textContent = !h ? "Hidden during the blind test." :
    `Input ${h.pregainDb >= 0 ? "+" : ""}${h.pregainDb.toFixed(1)} dB · loudest path ${h.worstOutput} ` +
    `${h.peakGainDb >= 0 ? "+" : ""}${h.peakGainDb.toFixed(1)} dB (${h.worstCase})` +
    (h.trimDb ? ` · level match ${h.trimDb.toFixed(1)} dB` : "");
  const table = clear($("protTable"));
  const prot = live?.protection || {};
  table.append(el("thead", {}, el("tr", {}, ...["Speaker", "Bass cut", "Limit", "Excursion", "Thermal"].map((t) => el("th", { text: t })))));
  const body = el("tbody");
  const bar = (frac, color) => el("span", { class: "bar" }, el("i", { style: `width:${Math.min(100, frac * 100).toFixed(1)}%;background:${color}` }));
  for (const slot of Object.keys(prot).sort()) {
    const p = prot[slot];
    const xf = p.x !== null && p.xmax ? p.x / p.xmax : null;
    const th = Math.max(p.coil, p.magnet);
    const lim = Math.max(0, p.gr - (p.thermalDb || 0));
    body.append(el("tr", {},
      el("td", { text: slot }),
      el("td", { title: "Dynamic bass EQ: how much the low shelf cuts the bass right now (only the bass, not the voice)" },
        el("span", { class: "num", text: p.bassCut > 0.05 ? `−${p.bassCut.toFixed(1)} dB` : "—" })),
      el("td", {}, el("span", { class: "num", style: lim > 0.5 ? "color:var(--warning)" : "", text: lim > 0.05 ? `−${lim.toFixed(1)} dB` : "—" })),
      el("td", { title: xf === null ? "Tweeters have no excursion model; their high-pass protects them" : `${p.x.toFixed(1)} of ${p.xmax} mm Xmax` },
        xf === null ? el("span", { class: "num", text: "n/a" }) :
        el("span", {}, bar(xf, status(xf, 0.7, 0.95)), el("span", { class: "num", text: `${Math.round(xf * 100)}%` }))),
      el("td", { title: `Voice coil ${Math.round(p.coil * 100)}% · magnet ${Math.round(p.magnet * 100)}% of the long-term rating` },
        bar(th, status(th, 0.7, 1.0)),
        el("span", { class: "num", style: p.thermalDb > 0.1 ? "color:var(--critical)" : "", text: p.thermalDb > 0.1 ? `−${p.thermalDb.toFixed(1)} dB` : `${Math.round(th * 100)}%` }))));
  }
  table.append(body);
}

function renderVeil() {
  let veil = $("blindVeil");
  const on = (S.blind && !S.blind.done) || (S.imageTest && !S.imageTest.done);
  if (!on) { veil?.remove(); return; }
  if (!veil) {
    veil = el("div", { id: "blindVeil", class: "blind-veil", role: "dialog", "aria-modal": "true", "aria-labelledby": "veilTitle" },
      el("div", {}, el("h2", { id: "veilTitle", text: "Listening test running" }),
        el("p", { text: "The monitor is hidden so the graphs cannot tell you which tune is playing. Listen and answer in the Control window; the monitor comes back when the test ends." })));
    document.body.append(veil);
  }
}

let lastDraw = 0;
connect({
  onFrame: (fr) => {
    live = fr;
    connected = true;
    const now = performance.now();
    if (!S || now - lastDraw < 150) return;
    lastDraw = now;
    renderLive();
    renderMeters();
    renderProtection();
    renderTiles();
    transport.live(fr, true);
  },
  onRev: () => loadAll(),
  onStatus: (ok) => { connected = ok; transport.live(live, ok); },
});
loadAll();
