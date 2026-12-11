// Shared by the control window and the live monitor window.
// All text that comes from data (slot, seat and module names) is inserted with textContent.

export const SVGNS = "http://www.w3.org/2000/svg";

export async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok || data.ok === false) throw new Error(data.error || res.statusText);
  return data;
}

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
}

export function svg(tag, attrs = {}, parent) {
  const node = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null) continue;
    if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  if (parent) parent.append(node);
  return node;
}

export function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }

export function css(name) { return getComputedStyle(document.body).getPropertyValue(name).trim(); }

// ---- theme: dark studio by default, light on request ---------------------------------------------
export function initTheme(button) {
  const apply = (t) => {
    if (t === "light") document.documentElement.dataset.theme = "light";
    else delete document.documentElement.dataset.theme;
  };
  apply(localStorage.getItem("ics-theme"));
  button?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    localStorage.setItem("ics-theme", next);
    apply(next);
    window.dispatchEvent(new Event("themechange"));
  });
  window.addEventListener("storage", (e) => {       // keep the other window in the same theme
    if (e.key === "ics-theme") { apply(e.newValue); window.dispatchEvent(new Event("themechange")); }
  });
}

// Range inputs show their fill (accent up to the thumb).
export function paintRange(r) {
  const p = ((+r.value - +r.min) / ((+r.max - +r.min) || 1)) * 100;
  r.style.setProperty("--fill", `${p}%`);
}
export function paintRanges(root = document) { root.querySelectorAll("input[type=range]").forEach(paintRange); }
document.addEventListener("input", (e) => { if (e.target.matches?.("input[type=range]")) paintRange(e.target); });

// ---- toast (instead of alert) ---------------------------------------------------------------------
let toastTimer;
export function toast(message, error = false) {
  let t = document.getElementById("toast");
  if (!t) { t = el("div", { id: "toast", role: "status", "aria-live": "polite" }); document.body.append(t); }
  t.className = "toast" + (error ? " error" : "");
  t.textContent = message;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, error ? 7000 : 3000);
}

// ---- LED meter with peak hold and clip latch --------------------------------------------------------
// Scale: -60..0 dBFS. Green to -12 dBFS (80%), amber to -3 dBFS (95%), red above.
const pos = (db) => Math.max(0, Math.min(100, ((db + 60) / 60) * 100));
export function ledMeter(label) {
  const lvl = el("div", { class: "lvl" });
  const hold = el("div", { class: "hold" });
  const bar = el("div", { class: "led", role: "meter", "aria-valuemin": -60, "aria-valuemax": 0, "aria-label": label }, lvl, hold);
  bar._hold = -120; bar._holdT = 0;
  return bar;
}
export function setLed(bar, rmsDb, peakDb) {
  const now = performance.now();
  if (peakDb >= bar._hold || now - bar._holdT > 1500) { bar._hold = peakDb; bar._holdT = now; }
  bar.style.setProperty("--off", `${100 - pos(rmsDb)}%`);
  bar.style.setProperty("--hold", `calc(${pos(bar._hold)}% - 3px)`);
  bar.setAttribute("aria-valuenow", Math.round(rmsDb));
}

// ---- sources -----------------------------------------------------------------------------------------
export const SOURCES = [
  ["pink-front", "Pink noise · FL + FR"],
  ["pink-front-corr", "Pink · FL + FR correlated (phantom centre)"],
  ["pink-all", "Pink noise · all channels"],
  ["pink-c", "Pink noise · centre"],
  ["pink-lfe", "Pink noise · LFE"],
  ["sine", "Sine 1 kHz · FL + FR"],
  ["scene", "Stereo scene · upmix demo"],
  ["immersive", "Immersive demo · 7.1.4 + objects"],
  ["file", "Music file (WAV, FLAC, Dolby)…"],
  ["silence", "Silence"],
];
export function sourceKey(src) {
  if (["silence", "file", "sine", "scene", "immersive"].includes(src.kind)) return src.kind;
  const ch = (src.channels || []).join(",");
  if (ch === "FL,FR") return src.correlated ? "pink-front-corr" : "pink-front";
  if (ch === "C") return "pink-c";
  if (ch === "LFE") return "pink-lfe";
  return "pink-all";
}
export function sourceCommand(key, channels) {
  const m = {
    "pink-front": { kind: "pink", channels: ["FL", "FR"] },
    "pink-front-corr": { kind: "pink", channels: ["FL", "FR"], correlated: true },
    "pink-all": { kind: "pink", channels },
    "pink-c": { kind: "pink", channels: ["C"] },
    "pink-lfe": { kind: "pink", channels: ["LFE"] },
    sine: { kind: "sine", channels: ["FL", "FR"], freqHz: 1000 },
    silence: { kind: "silence" },
    scene: { kind: "scene" },
    immersive: { kind: "immersive" },
  };
  if (key === "file") {
    const path = prompt("Path to an audio file on this computer: WAV, FLAC, or Dolby Digital / Digital Plus / TrueHD (.ac3, .ec3, .mkv, .mp4). Stereo is up-mixed; 5.1, 7.1 and 7.1.4 play on their own channels.");
    return path ? { kind: "file", path: path.trim().replace(/^"|"$/g, "") } : null;
  }
  return m[key];
}

export const TUNE_LABEL = { default: "A · Safe default", calibrated: "B · Calibrated", manual: "C · Your tune" };
export const TUNE_LETTER = { default: "A", calibrated: "B", manual: "C" };

// ---- transport bar: shared by both windows -------------------------------------------------------------
const LOGO = '<svg viewBox="0 0 16 16" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round"><path d="M2 6v4h3l4 3V3L5 6z" fill="#fff" stroke="none"/><path d="M11 5.5a3.5 3.5 0 0 1 0 5"/><path d="M12.8 3.6a6 6 0 0 1 0 8.8"/></svg>';

export function mountTransport(root, page, { reload }) {
  const send = async (cmd) => {
    try { await api("/api/control", cmd); } catch (err) { toast(err.message, true); }
    await reload();
  };
  const logo = el("div", { class: "logo", "aria-hidden": "true" });
  logo.innerHTML = LOGO;                                   // static, trusted markup
  const vehicle = el("span", { class: "sub", text: "" });
  const seats = el("div", { class: "seg", role: "radiogroup", "aria-label": "Listen from seat" });
  const tunes = el("div", { class: "seg abc", role: "radiogroup", "aria-label": "Tune" });
  const match = el("button", { type: "button", class: "toggle match", "aria-pressed": "true",
    title: "Level-match A/B/C at your seat. A louder version always sounds better for a moment, so compare at equal loudness.",
    text: "= LEVEL" });
  const matchOut = el("span", { class: "readout small", title: "Trim on the tune you hear, to match the quietest" });
  const source = el("select", { "aria-label": "Source" }, ...SOURCES.map(([v, t]) => el("option", { value: v, text: t })));
  const vol = el("input", { type: "range", min: -60, max: 0, step: 1, "aria-label": "Master volume" });
  const volOut = el("span", { class: "readout" });
  const mute = el("button", { type: "button", class: "mute", "aria-pressed": "false", title: "Mute (Space)", text: "MUTE" });
  const earL = ledMeter("Left ear"), earR = ledMeter("Right ear");
  const clipL = el("span", { class: "clip", title: "Left ear limiting" }), clipR = el("span", { class: "clip", title: "Right ear limiting" });
  const leds = el("div", { class: "leds" });
  const theme = el("button", { type: "button", class: "ghost", title: "Light or dark theme", text: "◐", "aria-label": "Toggle light or dark theme" });

  root.append(
    el("div", { class: "brandmark" }, logo, el("div", {}, el("h1", { text: "ICS Studio" }), vehicle)),
    el("nav", { class: "winswitch", "aria-label": "Windows" },
      el("a", { href: "/", target: "ics-control", "aria-current": page === "control" ? "page" : null, text: "Control" }),
      el("a", { href: "/monitor", target: "ics-monitor", "aria-current": page === "monitor" ? "page" : null, text: "Monitor ↗" })),
    el("div", { class: "tgroup" }, el("span", { class: "label", text: "Seat" }), seats),
    el("div", { class: "tgroup" }, el("span", { class: "label", text: "Tune" }), tunes, match, matchOut),
    el("div", { class: "tgroup" }, el("span", { class: "label", text: "Source" }), source),
    el("div", { class: "tgroup fader" }, el("span", { class: "label", text: "Master" }), vol, volOut, mute),
    el("div", { class: "tgroup ears" }, el("span", { text: "L" }), el("div", { style: "display:flex;gap:4px;align-items:center" }, earL, clipL),
      el("span", { text: "R" }), el("div", { style: "display:flex;gap:4px;align-items:center" }, earR, clipR)),
    leds, theme,
  );
  initTheme(theme);
  earL.style.width = earR.style.width = "104px";

  let S = null;
  let volTimer;
  vol.addEventListener("input", () => {
    volOut.textContent = `${fmtDb(+vol.value, 0)} dB`;
    clearTimeout(volTimer);
    volTimer = setTimeout(() => api("/api/control", { action: "volume", db: +vol.value }), 60);
  });
  mute.addEventListener("click", () => send({ action: "mute", muted: !(S && S.settings.muted) }));
  match.addEventListener("click", () => send({ action: "match", on: !(S && S.match.on) }));
  source.addEventListener("change", () => {
    const cmd = sourceCommand(source.value, S.channels);
    if (!cmd) { source.value = sourceKey(S.settings.source); return; }
    send({ action: "source", levelDbfs: -20, ...cmd });
  });

  document.addEventListener("keydown", (e) => {
    if (!S || e.ctrlKey || e.metaKey || e.altKey || e.target.matches("input, select, textarea")) return;
    const n = parseInt(e.key, 10);
    if (n >= 1 && n <= S.seats.length) { send({ action: "seat", seat: S.seats[n - 1].name }); e.preventDefault(); return; }
    const blind = S.blind && !S.blind.done;
    if (blind) {
      const label = e.key.toUpperCase();
      if (S.blind.labels.includes(label) && !e.shiftKey) { send({ action: "blindPlay", label }); e.preventDefault(); return; }
    } else {
      const t = { a: "default", b: "calibrated", c: "manual" }[e.key.toLowerCase()];
      if (t && S.tunes.includes(t) && !e.shiftKey) { send({ action: "tune", tune: t }); e.preventDefault(); return; }
    }
    if (e.key === " " && !e.target.matches("button")) { mute.click(); e.preventDefault(); }
  });

  return {
    send,
    update(state) {
      S = state;
      vehicle.textContent = `${state.vehicle} · ${state.slots.filter((x) => x.playing).length} speakers`;
      clear(seats);
      state.seats.forEach((st, i) => seats.append(el("button", { type: "button", role: "radio", title: `Listen from ${st.name} (${i + 1})`,
        "aria-pressed": String(st.name === state.settings.seat), "aria-checked": String(st.name === state.settings.seat),
        text: st.name, onclick: () => send({ action: "seat", seat: st.name }) })));
      clear(tunes);
      const blind = state.blind && !state.blind.done;
      tunes.classList.toggle("blind", !!blind);
      if (blind) {
        for (const label of state.blind.labels) {
          tunes.append(el("button", { type: "button", role: "radio", title: `Blind ${label} (key ${label})`,
            "aria-pressed": String(label === state.blind.playing), "aria-checked": String(label === state.blind.playing),
            text: label, onclick: () => send({ action: "blindPlay", label }) }));
        }
      } else {
        for (const t of ["default", "calibrated", "manual"].filter((x) => state.tunes.includes(x))) {
          tunes.append(el("button", { type: "button", role: "radio", title: `${TUNE_LABEL[t]} (${TUNE_LETTER[t]})`,
            "aria-pressed": String(t === state.settings.tune), "aria-checked": String(t === state.settings.tune),
            text: TUNE_LETTER[t], onclick: () => send({ action: "tune", tune: t }) }));
        }
      }
      match.setAttribute("aria-pressed", String(state.match.on));
      match.disabled = !!state.blind;
      const off = state.match.offsets?.[state.settings.tune];
      matchOut.textContent = blind ? "blind" : state.match.on && off !== undefined ? `${off === 0 ? "ref" : fmtDb(off, 1) + " dB"}` : "";
      source.value = sourceKey(state.settings.source);
      if (document.activeElement !== vol) {
        vol.value = state.settings.volumeDb;
        const extra = state.listening?.volume?.speedOffsetDb || 0;
        volOut.textContent = `${fmtDb(state.settings.volumeDb, 0)} dB${extra ? ` ${fmtDb(extra, 0)}` : ""}`;
        volOut.title = extra ? `Speed-dependent volume adds ${fmtDb(extra, 1)} dB (playing at ${fmtDb(state.settings.effectiveVolumeDb, 1)} dB)` : "";
      }
      mute.setAttribute("aria-pressed", String(state.settings.muted));
      paintRanges(root);
    },
    live(frame, connected) {
      if (frame) {
        const [l, r] = frame.ears || [-120, -120];
        setLed(earL, l - 3, l); setLed(earR, r - 3, r);
        clipL.classList.toggle("on", l > -1.2); clipR.classList.toggle("on", r > -1.2);
      }
      const clips = frame ? Object.values(frame.meters || {}).reduce((a, m) => a + m.clips, 0) : 0;
      const cpu = frame ? frame.cpu : 0;
      clear(leds);
      const led = (cls, text, title) => leds.append(el("span", { class: `ledi ${cls}`, title: title || "" }, el("i"), text));
      led(connected ? "on-good" : "on-warn", connected ? "Live" : "Reconnecting", "Connection to the engine");
      led(cpu < 50 ? "on-good" : cpu < 80 ? "on-warn" : "on-crit", `DSP ${cpu.toFixed(0)}%`, "Processing time per audio block");
      led(clips ? "on-crit" : "", clips ? `Clip ${clips}` : "Clip", "Any speaker output hit full scale");
      led(frame?.xruns ? "on-warn" : "", `Dropouts ${frame?.xruns || 0}`, "Audio blocks the engine could not deliver in time");
      const prot = Object.values(frame?.protection || {});
      const lim = prot.filter((p) => p.gr - (p.thermalDb || 0) > 0.5).length;
      const hot = prot.filter((p) => p.thermalDb > 0.1).length;
      led(lim ? "on-warn" : "", lim ? `Limit ${lim}` : "Limit", "Outputs where the peak or excursion limiter is reducing gain right now");
      led(hot ? "on-crit" : "", hot ? `Thermal ${hot}` : "Thermal", "Outputs turned down to keep a driver within its power rating");
      if (S?.audio?.backend !== "HeadphoneOutput") led("on-warn", "No audio device", S?.audio?.note || "Running on a virtual clock");
      if (frame?.busy || S?.busy) led("on-warn", (frame?.busy || S.busy) + "…");
    },
  };
}

// ---- categories: fixed slot order, never cycled -----------------------------------------------
export const TYPE_GROUPS = [
  { key: "subwoofer", label: "Subwoofer", color: "--series-1" },
  { key: "woofer", label: "Woofer", color: "--series-2" },
  { key: "coax2way", label: "Coaxial", color: "--series-3" },
  { key: "midrange", label: "Midrange", color: "--series-4" },
  { key: "fullrange", label: "Full-range", color: "--series-5" },
  { key: "tweeter", label: "Tweeter", color: "--series-6" },
];
export const POSITION_GROUPS = [
  { key: "sub", label: "Subwoofer", color: "--series-1" },
  { key: "front", label: "Front L/R", color: "--series-2" },
  { key: "centre", label: "Centre", color: "--series-3" },
  { key: "rear", label: "Rear & sides", color: "--series-4" },
  { key: "height", label: "Height", color: "--series-5" },
  { key: "headrest", label: "Headrest", color: "--series-6" },
];

export function positionOf(group) {
  if (!group) return null;
  if (group === "LFE") return "sub";
  if (group === "FL" || group === "FR") return "front";
  if (group === "C") return "centre";
  if (group.startsWith("HR_")) return "headrest";
  if (group.startsWith("T")) return "height";
  return "rear";
}

// ---- tooltip ------------------------------------------------------------------------------------
const tip = () => document.getElementById("tooltip");
export function showTip(evt, head, rows) {
  const t = tip();
  clear(t);
  t.append(el("div", { class: "tt-head", text: head }));
  for (const r of rows) {
    const key = r.color ? el("span", { class: r.key === "rect" ? "key-rect" : "key-line", style: `background:var(${r.color})` }) : null;
    t.append(el("div", { class: "tt-row" }, key, el("strong", { text: r.value }), el("span", { class: "name", text: r.name })));
  }
  t.hidden = false;
  const pad = 14;
  let x = evt.clientX + pad, y = evt.clientY + pad;
  const box = t.getBoundingClientRect();
  if (x + box.width > innerWidth - 8) x = evt.clientX - box.width - pad;
  if (y + box.height > innerHeight - 8) y = evt.clientY - box.height - pad;
  t.style.left = `${x}px`;
  t.style.top = `${y}px`;
}
export function hideTip() { const t = tip(); if (t) t.hidden = true; }

// ---- bands ----------------------------------------------------------------------------------------
export const TICK_BANDS = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
export function fmtHz(f) { return f >= 1000 ? `${+(f / 1000).toFixed(f >= 10000 ? 0 : 1)}k` : `${f}`; }
export function fmtDb(v, digits = 1) {
  if (v === null || v === undefined || !isFinite(v)) return "–";
  const s = v.toFixed(digits);
  return v > 0 ? `+${s}` : s.replace("-", "−");
}

// Plot frame: band-index x scale shared by every chart so the columns line up.
export function frame(node, bands, { left = 42, right = 8, top = 8, bottom = 22 } = {}) {
  const w = node.clientWidth || node.getBoundingClientRect().width || 600;
  const h = node.clientHeight || node.getBoundingClientRect().height || 200;
  node.setAttribute("viewBox", `0 0 ${w} ${h}`);
  clear(node);
  const pw = w - left - right, ph = h - top - bottom;
  const bw = pw / bands.length;
  return { w, h, left, right, top, bottom, pw, ph, bw, x: (i) => left + (i + 0.5) * bw };
}

export function xAxis(g, f, bands) {
  const axis = svg("g", { class: "axis" }, g);
  bands.forEach((b, i) => {
    if (TICK_BANDS.includes(b)) svg("text", { x: f.x(i), y: f.h - 6, "text-anchor": "middle", text: fmtHz(b) }, axis);
  });
  svg("text", { x: f.w - f.right, y: f.h - 6, "text-anchor": "end", text: "Hz" }, axis);
}

export function yAxis(g, f, y, ticks, unit = "dB") {
  const axis = svg("g", { class: "axis" }, g);
  for (const t of ticks) {
    svg("line", { x1: f.left, x2: f.w - f.right, y1: y(t), y2: y(t), class: "gridline" }, axis);
    svg("text", { x: f.left - 6, y: y(t) + 4, "text-anchor": "end", text: `${t}` }, axis);
  }
  svg("text", { x: 2, y: f.top + 10, "text-anchor": "start", text: unit }, axis);
}

// Rect with rounded data-end (4px) and a square baseline end.
export function barPath(x, y0, y1, w, r = 4) {
  const top = Math.min(y0, y1), bot = Math.max(y0, y1), h = bot - top;
  const rr = Math.min(r, h, w / 2);
  if (h <= 0) return "";
  if (y1 < y0) { // grows upwards, rounded top
    return `M${x},${bot} V${top + rr} Q${x},${top} ${x + rr},${top} H${x + w - rr} Q${x + w},${top} ${x + w},${top + rr} V${bot} Z`;
  }
  return `M${x},${top} V${bot - rr} Q${x},${bot} ${x + rr},${bot} H${x + w - rr} Q${x + w},${bot} ${x + w},${bot - rr} V${top} Z`;
}

// Diverging colour: deficit (blue) <- neutral grey -> excess (red), clipped at +-range.
function hex(c) {
  c = c.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(c.slice(i, i + 2), 16));
}
export function divergingColor(v, range = 6) {
  const t = Math.max(-1, Math.min(1, v / range));
  const mid = hex(css("--div-mid")), pole = hex(css(t < 0 ? "--div-neg" : "--div-pos"));
  const a = Math.abs(t);
  const mix = mid.map((m, i) => Math.round(m + (pole[i] - m) * a));
  return `rgb(${mix.join(",")})`;
}

// ---- live connection: stream + revision tracking ------------------------------------------------
export function connect({ onFrame, onRev, onStatus }) {
  let lastRev = null;
  let source;
  const open = () => {
    source = new EventSource("/api/stream");
    source.onmessage = (e) => {
      const frame = JSON.parse(e.data);
      if (!frame || !frame.seats) return;
      if (lastRev !== null && frame.rev !== lastRev) onRev?.(frame.rev);
      lastRev = frame.rev;
      onStatus?.(true);
      onFrame(frame);
    };
    source.onerror = () => {
      onStatus?.(false);
      source.close();
      setTimeout(open, 1500);
    };
  };
  open();
}

// Power-domain smoothing of live dB arrays (exponential, per key).
export class Smoother {
  constructor(alpha = 0.35) { this.alpha = alpha; this.state = new Map(); }
  db(key, values) {
    const p = values.map((v) => 10 ** (v / 10));
    const prev = this.state.get(key);
    const next = prev && prev.length === p.length ? prev.map((q, i) => q + this.alpha * (p[i] - q)) : p;
    this.state.set(key, next);
    return next.map((q) => 10 * Math.log10(Math.max(q, 1e-20)));
  }
  reset() { this.state.clear(); }
}

export function statusChips(container, items) {
  clear(container);
  for (const it of items) {
    if (!it) continue;
    container.append(el("span", { class: "chip", title: it.title || "" },
      it.icon ? el("span", { class: "icon", text: it.icon, "aria-hidden": "true" }) : null, it.text));
  }
}
