import {
  api, el, svg, clear, connect, showTip, hideTip, fmtDb, TYPE_GROUPS, mountTransport, toast, paintRanges, TUNE_LABEL,
} from "/common.js";

const $ = (id) => document.getElementById(id);
let S = null;            // server state
let E = null;            // filter responses per output (for the EQ editor)
let eqSel = null;        // selected manual band index
let selected = null;     // selected slot id
let placing = null;      // { slot, module, z } while choosing a position on the plan
let liveFrame = null, connected = false;
const transport = mountTransport(document.getElementById("transport"), "control", { reload: () => load() });

const typeColor = (kind) => (TYPE_GROUPS.find((g) => g.key === kind) || TYPE_GROUPS[4]).color;

async function load() {
  [S, E] = await Promise.all([api("/api/state"), api("/api/eq")]);
  render();
}

async function send(cmd) {
  try {
    await api("/api/control", cmd);
  } catch (err) {
    toast(err.message.trim().split(String.fromCharCode(10)).pop().trim() || err.message, true);
  }
  await load();
}

// ---- rendering ----------------------------------------------------------------------------------
function render() {
  transport.update(S);
  transport.live(liveFrame, connected);
  renderControls();
  renderPlan();
  renderSlotPanel();
  renderFree();
  renderSolo();
  renderMetrics();
  renderAcoustics();
  renderIssues();
  renderTuning();
  renderBlind();
  renderConditions();
  renderProgram();
  renderDsp();
  renderImaging();
  renderZones();
  renderAnc();
}

function seg(container, items, current, onPick) {
  clear(container);
  for (const it of items) {
    container.append(el("button", {
      type: "button", role: "radio", "aria-pressed": String(it.value === current), "aria-checked": String(it.value === current),
      text: it.label, onclick: () => onPick(it.value),
    }));
  }
}

function renderControls() {
  const st = S.settings;
  const pre = clear($("preset"));
  for (const p of S.presets) pre.append(el("option", { value: p, text: `${p} (${S.presetSeats[p].join(", ")})` }));
  pre.value = st.preset;
  $("toneBass").value = st.tone.bassDb;
  $("bassOut").textContent = `${fmtDb(st.tone.bassDb, 1)} dB`;
  $("toneTreble").value = st.tone.trebleDb;
  $("trebleOut").textContent = `${fmtDb(st.tone.trebleDb, 1)} dB`;
  $("yaw").value = st.headYaw;
  $("yawOut").textContent = `${st.headYaw}°`;
  paintRanges();
}

// Plan geometry: x forward (up on screen), y right.
function planGeometry(node) {
  const W = node.clientWidth || 360, H = node.clientHeight || 560, pad = 18;
  node.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const [x0, y0] = S.cabin.boxMin, [x1, y1] = S.cabin.boxMax;
  // Leave room for the hood (front) and trunk (rear) around the cabin.
  const scale = Math.min((W - 2 * pad) / ((y1 - y0) * 1.22), (H - 2 * pad) / ((x1 - x0) * 1.42));
  const ox = (W - (y1 - y0) * scale) / 2, oy = pad + (x1 - x0) * 0.24 * scale;
  return {
    W, H, scale,
    P: (x, y) => [ox + (y - y0) * scale, oy + (x1 - x) * scale],
    inv: (sx, sy) => [x1 - (sy - oy) / scale, y0 + (sx - ox) / scale],
    box: [ox, oy, (y1 - y0) * scale, (x1 - x0) * scale],
  };
}

function renderPlan() {
  const node = clear($("planSvg"));
  if (!S.cabin) return;
  const g = planGeometry(node);
  node.classList.toggle("placing", !!placing);
  const [bx, by, bw, bh] = g.box;
  drawCar(node, bx, by, bw, bh);

  for (const seat of S.seats) {
    const [ex, ey, ez] = seat.ear;
    const [cx, cy] = g.P(ex - 0.08, ey);
    const w = 0.46 * g.scale, h = 0.55 * g.scale;
    const listening = seat.name === S.settings.seat;
    const grp = svg("g", { class: "seat-shape", tabindex: 0, role: "button", "aria-label": `Listen from ${seat.name}` }, node);
    svg("rect", { x: cx - w / 2, y: cy - h / 2, width: w, height: h, rx: 8, fill: "var(--grid)",
      stroke: listening ? "var(--text-primary)" : "none", "stroke-width": 2 }, grp);
    const [hx, hy] = g.P(ex, ey);
    svg("circle", { cx: hx, cy: hy, r: 0.085 * g.scale, fill: listening ? "var(--text-primary)" : "var(--axis)" }, grp);
    svg("text", { x: cx, y: cy + h / 2 - 6, "text-anchor": "middle", class: "tick", text: seat.name + (listening ? " 🎧" : "") }, grp);
    const pick = () => send({ action: "seat", seat: seat.name });
    grp.addEventListener("click", (e) => { if (!placing) { e.stopPropagation(); pick(); } });
    grp.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") pick(); });
  }

  const soloSet = new Set(S.settings.solo), muteSet = new Set(S.settings.mutedOutputs);
  for (const slot of S.slots) {
    if (!slot.pos) continue;
    const [sx, sy] = g.P(slot.pos[0], slot.pos[1]);
    const high = slot.pos[2] >= 1.05;
    const grp = svg("g", { class: "speaker", tabindex: 0, role: "button", "aria-label": `Slot ${slot.id}` }, node);
    const dim = slot.module && ((soloSet.size && !soloSet.has(slot.id)) || muteSet.has(slot.id));
    grp.setAttribute("opacity", dim ? 0.3 : 1);
    if (slot.id === selected) svg("circle", { cx: sx, cy: sy, r: 12, fill: "none", stroke: "var(--text-primary)", "stroke-width": 1.5 }, grp);
    if (slot.module) {
      const fill = `var(${typeColor(slot.module.kind)})`;
      if (high) svg("path", { d: `M${sx},${sy - 8} L${sx + 7.5},${sy + 5} L${sx - 7.5},${sy + 5} Z`, fill, stroke: "var(--surface-1)", "stroke-width": 2 }, grp);
      else svg("circle", { cx: sx, cy: sy, r: 6, fill, stroke: "var(--surface-1)", "stroke-width": 2 }, grp);
      if (slot.free) svg("circle", { cx: sx, cy: sy, r: 9.5, fill: "none", stroke: "var(--text-secondary)", "stroke-width": 1 }, grp);
    } else {
      svg("circle", { cx: sx, cy: sy, r: 5, fill: "var(--surface-1)", stroke: "var(--axis)", "stroke-width": 1.5 }, grp);
    }
    svg("circle", { cx: sx, cy: sy, r: 13, fill: "transparent" }, grp);   // hit target
    grp.addEventListener("pointermove", (e) => showTip(e, slot.id, [
      { value: slot.module ? slot.module.model : "empty", name: slot.module ? slot.module.kind : "slot" },
      { value: slot.group || "–", name: "channel group" },
      { value: `${slot.pos[2].toFixed(2)} m`, name: "height" },
      ...(slot.location ? [{ value: `±${(slot.location.uncertaintyM * 100).toFixed(0)} cm`, name: "located acoustically" }] : []),
    ]));
    grp.addEventListener("pointerleave", hideTip);
    grp.addEventListener("click", (e) => { if (!placing) { e.stopPropagation(); select(slot.id); } });
    grp.addEventListener("keydown", (e) => { if (e.key === "Enter") select(slot.id); });
  }

  node.onclick = (e) => {
    if (!placing) return;
    const r = node.getBoundingClientRect();
    const sx = (e.clientX - r.left) * (g.W / r.width), sy = (e.clientY - r.top) * (g.H / r.height);
    const [x, y] = g.inv(sx, sy);
    const at = [+x.toFixed(3), +y.toFixed(3), placing.z];
    const cmd = { action: "attach", slot: placing.slot, module: placing.module, at };
    placing = null;
    send(cmd);
  };

  const legend = clear($("planLegend"));
  const kinds = new Set(S.slots.filter((s) => s.module).map((s) => s.module.kind));
  for (const t of TYPE_GROUPS) {
    if (kinds.has(t.key)) legend.append(el("span", {}, el("span", { class: "key-dot", style: `background:var(${t.color})` }), t.label));
  }
  legend.append(el("span", {}, el("span", { class: "key-ring" }), "Empty slot"));
  legend.append(el("span", { text: "▲ height (above 1.05 m)" }));
  if (placing) legend.append(el("span", { class: "banner", text: `Click where the ${placing.module} is mounted (height ${placing.z} m) · Esc to cancel` }));
}

// Top view of a car body around the cabin box (front at the top).
function drawCar(node, bx, by, bw, bh) {
  const ex = bw * 0.1, top = by - bh * 0.22, bot = by + bh * 1.16, L = bx - ex, R = bx + bw + ex;
  const wheel = (cx, cy) => svg("rect", { x: cx - bw * 0.06, y: cy - bh * 0.075, width: bw * 0.12, height: bh * 0.15, rx: 5, fill: "var(--axis)", opacity: 0.6 }, node);
  wheel(L + bw * 0.03, by - bh * 0.07); wheel(R - bw * 0.03, by - bh * 0.07);
  wheel(L + bw * 0.03, by + bh * 0.9); wheel(R - bw * 0.03, by + bh * 0.9);
  const body = [
    `M${L + bw * 0.18},${top}`, `Q${bx + bw / 2},${top - bh * 0.05} ${R - bw * 0.18},${top}`,
    `Q${R},${top + bh * 0.02} ${R},${top + bh * 0.16}`, `L${R},${bot - bh * 0.1}`,
    `Q${R},${bot} ${R - bw * 0.2},${bot}`, `L${L + bw * 0.2},${bot}`, `Q${L},${bot} ${L},${bot - bh * 0.1}`,
    `L${L},${top + bh * 0.16}`, `Q${L},${top + bh * 0.02} ${L + bw * 0.18},${top}`, "Z"].join(" ");
  svg("path", { d: body, fill: "var(--surface-2)", stroke: "var(--axis)", "stroke-width": 1.2 }, node);
  // Mirrors, windshield and rear window.
  svg("ellipse", { cx: L - 6, cy: by + bh * 0.02, rx: 7, ry: 4, fill: "var(--surface-2)", stroke: "var(--axis)" }, node);
  svg("ellipse", { cx: R + 6, cy: by + bh * 0.02, rx: 7, ry: 4, fill: "var(--surface-2)", stroke: "var(--axis)" }, node);
  svg("path", { d: `M${bx + 4},${by + 2} Q${bx + bw / 2},${by - bh * 0.09} ${bx + bw - 4},${by + 2}`, fill: "none", stroke: "var(--accent)", "stroke-width": 2, opacity: 0.55 }, node);
  svg("path", { d: `M${bx + 8},${by + bh - 2} Q${bx + bw / 2},${by + bh + bh * 0.05} ${bx + bw - 8},${by + bh - 2}`, fill: "none", stroke: "var(--accent)", "stroke-width": 2, opacity: 0.35 }, node);
  svg("rect", { x: bx, y: by, width: bw, height: bh, rx: 16, fill: "var(--surface-1)", stroke: "var(--border)" }, node);
  svg("text", { x: bx + bw / 2, y: top + bh * 0.1, "text-anchor": "middle", class: "tick", text: "FRONT" }, node);
}

function select(id) {
  selected = id;
  renderPlan();
  renderSlotPanel();
  if (S.outputs.some((o) => o.slot === id)) renderTuning();
}

// ---- EQ editor (RBJ cookbook, same formulas as the engine) ----------------------------------------------
const FS = 48000;
function biquad(kind, fc, q, g) {
  const A = 10 ** (g / 40), w = (2 * Math.PI * fc) / FS, c = Math.cos(w), sn = Math.sin(w);
  if (kind === "peak") {
    const al = sn / (2 * q);
    return [1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A];
  }
  const al = (sn / 2) * Math.SQRT2, sq = 2 * Math.sqrt(A) * al;       // shelf slope S = 1
  if (kind === "lowshelf") {
    return [A * ((A + 1) - (A - 1) * c + sq), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sq),
      (A + 1) + (A - 1) * c + sq, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sq];
  }
  return [A * ((A + 1) + (A - 1) * c + sq), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sq),
    (A + 1) - (A - 1) * c + sq, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sq];
}
function biquadDb(co, f) {
  const w = (2 * Math.PI * f) / FS, c1 = Math.cos(w), s1 = Math.sin(w), c2 = Math.cos(2 * w), s2 = Math.sin(2 * w);
  const [b0, b1, b2, a0, a1, a2] = co;
  const nr = b0 + b1 * c1 + b2 * c2, ni = -(b1 * s1 + b2 * s2), dr = a0 + a1 * c1 + a2 * c2, di = -(a1 * s1 + a2 * s2);
  return 10 * Math.log10((nr * nr + ni * ni) / (dr * dr + di * di));
}
const manualDb = (filters, freqs) => freqs.map((f) => filters.reduce((acc, b) => acc + (b.enabled && b.gainDb ? biquadDb(biquad(b.kind, b.fcHz, b.q, b.gainDb), f) : 0), 0));

function renderEqEditor(panel, slot, edit) {
  const out = E?.outputs?.find((o) => o.slot === slot);
  const node = svg("svg", { class: "eqedit", role: "application", "aria-label": "EQ editor: drag bands, scroll for Q, double-click to add" });
  const legend = el("div", { class: "legend" },
    el("span", {}, el("span", { class: "key-line", style: "background:var(--text-secondary)" }), "Auto EQ"),
    el("span", {}, el("span", { class: "key-line", style: "background:var(--series-3)" }), "Your EQ"),
    el("span", {}, el("span", { class: "key-line", style: "background:var(--series-1)" }), "Combined"),
    el("span", {}, el("span", { class: "key-rect", style: "background:var(--axis);opacity:.5" }), "Speaker's band (crossover)"),
    el("span", { class: "why", text: "Drag a band · scroll = Q · double-click = add · Delete = remove · arrows nudge" }));
  panel.append(legend, node);
  if (!out) return;
  const bands = edit.filters.map((f) => ({ ...f }));
  requestAnimationFrame(() => drawEq(node, out, bands, slot));
}

function drawEq(node, out, bands, slot) {
  const W = node.clientWidth || 600, H = node.clientHeight || 300, L = 36, R = 10, T = 10, B = 22;
  node.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const pw = W - L - R, ph = H - T - B, lo = -18, hi = 12;
  const x = (f) => L + (Math.log10(f / 20) / 3) * pw;
  const fx = (px) => 20 * 10 ** (((px - L) / pw) * 3);
  const y = (v) => T + ((hi - Math.max(lo, Math.min(hi, v))) / (hi - lo)) * ph;
  const gy = (py) => hi - ((py - T) / ph) * (hi - lo);
  const freqs = E.freqs;
  const pathOf = (vals) => vals.map((v, i) => `${i ? "L" : "M"}${x(freqs[i]).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const toPoint = (e) => { const r = node.getBoundingClientRect(); return [(e.clientX - r.left) * (W / r.width), (e.clientY - r.top) * (H / r.height)]; };
  const send2 = (i, b) => tuneEdit(slot, "setFilter", { index: i, kind: b.kind, fcHz: b.fcHz, q: b.q, gainDb: b.gainDb, enabled: b.enabled });

  const draw = () => {
    clear(node);
    const axis = svg("g", { class: "axis" }, node);
    for (const t of [-18, -12, -6, 0, 6, 12]) {
      svg("line", { x1: L, x2: W - R, y1: y(t), y2: y(t), class: t === 0 ? "baseline" : "gridline" }, axis);
      svg("text", { x: L - 5, y: y(t) + 4, "text-anchor": "end", text: `${t > 0 ? "+" : ""}${t}` }, axis);
    }
    for (const t of [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]) {
      svg("line", { x1: x(t), x2: x(t), y1: T, y2: T + ph, class: "gridline" }, axis);
      svg("text", { x: x(t), y: H - 6, "text-anchor": "middle", text: t >= 1000 ? `${t / 1000}k` : `${t}` }, axis);
    }
    // The band this speaker plays (crossover), as a faint wash from the bottom.
    const xo = out.crossover.map((v) => Math.max(lo, v + lo + 6));
    svg("path", { d: `${pathOf(xo)}L${x(freqs[freqs.length - 1])},${y(lo)}L${x(freqs[0])},${y(lo)}Z`, fill: "var(--axis)", opacity: 0.25 }, node);
    const auto = out.autoEq;
    const mine = manualDb(bands, freqs);
    const sum = auto.map((v, i) => v + mine[i]);
    svg("path", { d: `${pathOf(mine)}L${x(freqs[freqs.length - 1])},${y(0)}L${x(freqs[0])},${y(0)}Z`, fill: "var(--series-3)", opacity: 0.12 }, node);
    svg("path", { d: pathOf(auto), fill: "none", stroke: "var(--text-secondary)", "stroke-width": 1.25 }, node);
    svg("path", { d: pathOf(mine), fill: "none", stroke: "var(--series-3)", "stroke-width": 1.5 }, node);
    svg("path", { d: pathOf(sum), fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round" }, node);
    bands.forEach((b, i) => {
      const cx = x(b.fcHz), cy = y(b.gainDb);
      const g = svg("g", { class: "eqnode", tabindex: 0, role: "slider", "aria-label": `Band ${i + 1}: ${Math.round(b.fcHz)} Hz, ${b.gainDb} dB, Q ${b.q}` }, node);
      if (i === eqSel) svg("circle", { cx, cy, r: 13, fill: "none", stroke: "var(--series-3)", "stroke-width": 1.5, opacity: 0.7 }, g);
      svg("circle", { cx, cy, r: 9, fill: b.enabled ? "var(--series-3)" : "var(--surface-3)", stroke: "var(--surface-2)", "stroke-width": 2 }, g);
      svg("text", { x: cx, y: cy + 3.5, "text-anchor": "middle", "font-size": 10, "font-weight": 700, fill: "#fff", text: `${i + 1}` }, g);
      svg("circle", { cx, cy, r: 16, fill: "transparent" }, g);
      const tip = (e) => showTip(e, `Band ${i + 1} · ${({ peak: "Peak", lowshelf: "Low shelf", highshelf: "High shelf" })[b.kind]}`, [
        { value: `${Math.round(b.fcHz)} Hz`, name: "frequency" }, { value: `${fmtDb(b.gainDb)} dB`, name: "gain" }, { value: b.q.toFixed(2), name: "Q (scroll)" }]);
      g.addEventListener("pointerdown", (e) => {
        // Track on the window: draw() replaces this element while dragging.
        e.preventDefault();
        eqSel = i;
        const start = { fc: b.fcHz, g: b.gainDb };
        const move = (ev) => {
          const [px, py] = toPoint(ev);
          b.fcHz = Math.round(Math.min(20000, Math.max(20, fx(px))));
          b.gainDb = Math.round(Math.min(9, Math.max(-18, gy(py))) * 10) / 10;
          draw();
          tip(ev);
        };
        const up = () => {
          window.removeEventListener("pointermove", move);
          hideTip();
          if (b.fcHz !== start.fc || b.gainDb !== start.g) send2(i, b); else draw();
        };
        window.addEventListener("pointermove", move);
        window.addEventListener("pointerup", up, { once: true });
      });
      g.addEventListener("pointermove", (e) => { if (!e.buttons) tip(e); });
      g.addEventListener("pointerleave", hideTip);
      let wheelTimer;
      g.addEventListener("wheel", (e) => {
        e.preventDefault();
        b.q = Math.round(Math.min(12, Math.max(0.3, b.q * (e.deltaY < 0 ? 1.12 : 1 / 1.12))) * 100) / 100;
        draw(); tip(e);
        clearTimeout(wheelTimer); wheelTimer = setTimeout(() => send2(i, b), 250);
      }, { passive: false });
      g.addEventListener("keydown", (e) => {
        const big = e.shiftKey ? 4 : 1;
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") b.fcHz = Math.round(Math.min(20000, Math.max(20, b.fcHz * 2 ** ((e.key === "ArrowRight" ? 1 : -1) * big / 24))));
        else if (e.key === "ArrowUp" || e.key === "ArrowDown") b.gainDb = Math.min(9, Math.max(-18, b.gainDb + (e.key === "ArrowUp" ? 0.5 : -0.5) * big));
        else if (e.key === "Delete" || e.key === "Backspace") { eqSel = null; tuneEdit(slot, "removeFilter", { index: i }); return; }
        else return;
        e.preventDefault(); e.stopPropagation();
        clearTimeout(wheelTimer); wheelTimer = setTimeout(() => send2(i, b), 300);
        draw(); node.querySelectorAll(".eqnode")[i]?.focus();
      });
    });
  };
  node.ondblclick = (e) => {
    if (e.target.closest(".eqnode")) return;
    const [px, py] = toPoint(e);
    eqSel = bands.length;
    tuneEdit(slot, "addFilter", { kind: "peak", fcHz: Math.round(fx(px)), q: 1.4, gainDb: Math.round(Math.min(9, Math.max(-18, gy(py))) * 2) / 2 });
  };
  draw();
}

// ---- tuning bench -----------------------------------------------------------------------------------
const ROLE_NAMES = { bass: "Bass-management high-pass", xo: "Crossover", band: "Band limit", protect: "Protection high-pass", phase: "Phase (all-pass)" };
const KIND_NAMES = { peak: "Peak", lowshelf: "Low shelf", highshelf: "High shelf" };
const tuneEdit = (slot, op, args = {}) => send({ action: "tuneEdit", slot, op, ...args });

function tuneSlot() {
  const outs = S.outputs;
  if (outs.some((o) => o.slot === selected)) return selected;
  return outs.length ? outs[0].slot : null;
}

function param(label, input, readout, why) {
  return el("div", { class: "param" }, el("span", { text: label }), input, readout, why ? el("span", { class: "why", text: why }) : null);
}

function renderTuning() {
  const slot = tuneSlot();
  const pick = clear($("tuneOut"));
  for (const o of S.outputs) pick.append(el("option", { value: o.slot, text: `${o.slot} · ${o.kind} · ${o.group}` }));
  pick.value = slot || "";
  const base = clear($("manualBase"));
  for (const t of S.tunes.filter((t) => t !== "manual")) base.append(el("option", { value: t, text: t === "calibrated" ? "B · Calibrated" : "A · Safe default" }));
  base.value = S.manualBase;
  const saved = clear($("savedTunes"));
  for (const n of S.savedTunes) saved.append(el("option", { value: n, text: n }));
  renderTarget();
  renderLearn();

  const panel = clear($("tuneOutPanel"));
  const out = S.outputs.find((o) => o.slot === slot);
  if (!out) { panel.append(el("p", { class: "hint", text: "No speakers are playing." })); return; }
  const edit = S.manual.outputs[slot] || { filters: [], trimDb: 0, delayMs: 0, invert: false, crossoverHz: {} };
  if (S.settings.tune === "hidden") panel.append(el("p", { class: "banner", text: "Listening test running: editing is paused until it ends." }));
  else if (S.settings.tune !== "manual") panel.append(el("p", { class: "banner", text: "You are listening to " + S.settings.tune + ". Any edit switches you to C · Your tune." }));

  // Level, delay, polarity.
  const trim = el("input", { type: "range", min: -24, max: 6, step: 0.5, value: edit.trimDb, "aria-label": "Level trim" });
  const trimOut = el("output", { text: `${fmtDb(edit.trimDb)} dB` });
  trim.addEventListener("input", () => { trimOut.textContent = `${fmtDb(+trim.value)} dB`; });
  trim.addEventListener("change", () => tuneEdit(slot, "trim", { db: +trim.value }));
  panel.append(param("Level trim", trim, trimOut, "Match loudness between speakers so the image sits where it should. Small steps: 0.5–1 dB is audible."));

  const delay = el("input", { type: "number", min: -5, max: 10, step: 0.02, value: edit.delayMs, "aria-label": "Delay trim (ms)" });
  const delayOut = el("output", { text: `${(edit.delayMs * 34.3).toFixed(1)} cm` });
  delay.addEventListener("input", () => { delayOut.textContent = `${(+delay.value * 34.3).toFixed(1)} cm`; });
  delay.addEventListener("change", () => tuneEdit(slot, "delay", { ms: +delay.value }));
  panel.append(param("Delay trim (ms)", delay, delayOut, "Sound travels 34.3 cm per ms. Delay the nearer speakers so all arrive together; fine steps align phase at the crossover (watch the summation chart)."));

  const inv = el("input", { type: "checkbox", "aria-label": "Invert polarity" });
  inv.checked = edit.invert;
  inv.addEventListener("change", () => tuneEdit(slot, "invert", { invert: inv.checked }));
  panel.append(param("Invert polarity", inv, el("span"), "A quick test at a crossover: the setting that gives MORE level (no dip) in the overlap band is the right one."));

  // Crossover and band filters.
  panel.append(el("h3", { text: "Filters that set this speaker's band" }));
  for (const f of out.filters) {
    const editable = ["xo", "band", "bass"].includes(f.role);
    const fc = el("input", { type: "number", min: 20, max: 20000, step: 10, value: Math.round(f.fcHz), disabled: !editable, "aria-label": `${f.role} frequency` });
    fc.addEventListener("change", () => tuneEdit(slot, "crossover", { stage: f.index, fcHz: +fc.value }));
    const label = `${ROLE_NAMES[f.role] || f.role} · ${f.type.replace("lr", "LR").replace("-hp", " high-pass").replace("-lp", " low-pass").replace("-ap", " all-pass")}`;
    panel.append(param(label + (f.edited ? " (edited)" : ""), fc, el("span", { class: "hint", text: "Hz" })));
  }
  panel.append(el("p", { class: "why", text: "Crossovers split the band between drivers. Lowering a tweeter's high-pass widens its range but costs power handling; the system refuses settings that could damage it." }));

  // EQ: draggable editor, then the same bands as a table for exact values.
  panel.append(el("h3", { text: "Parametric EQ" }));
  renderEqEditor(panel, slot, edit);
  const t = el("table", { class: "peq" });
  t.append(el("tr", {}, ...["", "Type", "Freq Hz", "Q", "Gain dB", "On", ""].map((h) => el("th", { text: h }))));
  for (const f of out.autoEq) {
    t.append(el("tr", { class: "auto" }, el("td", { text: "auto" }), el("td", { text: KIND_NAMES[f.type] || f.type }),
      el("td", { text: f.fcHz?.toFixed(0) }), el("td", { text: f.q?.toFixed(2) ?? "–" }), el("td", { text: fmtDb(f.gainDb) }),
      el("td", { text: "✓" }), el("td")));
  }
  edit.filters.forEach((f, i) => {
    const kind = el("select", {}, ...Object.entries(KIND_NAMES).map(([k, v]) => el("option", { value: k, text: v })));
    kind.value = f.kind;
    const fc = el("input", { type: "number", min: 20, max: 20000, step: 1, value: Math.round(f.fcHz) });
    const q = el("input", { type: "number", min: 0.3, max: 12, step: 0.1, value: f.q });
    const g = el("input", { type: "number", min: -18, max: 9, step: 0.5, value: f.gainDb });
    const on = el("input", { type: "checkbox" });
    on.checked = f.enabled;
    const commit = () => tuneEdit(slot, "setFilter", { index: i, kind: kind.value, fcHz: +fc.value, q: +q.value, gainDb: +g.value, enabled: on.checked });
    [kind, fc, q, g, on].forEach((x) => x.addEventListener("change", commit));
    t.append(el("tr", { class: i === eqSel ? "sel" : "" }, el("td", { text: `${i + 1} · yours` }), el("td", {}, kind), el("td", {}, fc), el("td", {}, q), el("td", {}, g), el("td", {}, on),
      el("td", {}, el("button", { type: "button", text: "✕", "aria-label": "Remove filter", onclick: () => tuneEdit(slot, "removeFilter", { index: i }) }))));
  });
  panel.append(t);
  panel.append(el("div", { class: "row" },
    el("button", { type: "button", text: "Add filter", onclick: () => tuneEdit(slot, "addFilter", { kind: "peak", fcHz: 1000, q: 2, gainDb: -3 }) }),
    el("span", { class: "why", text: "Rule of thumb: cut peaks, don't fill dips (a narrow dip that moves when you change seat is a cancellation; EQ can't fix it). High Q only below ~300 Hz, for cabin modes." })));
}

function renderTarget() {
  const box = clear($("targetPanel"));
  const tg = S.target;
  const mk = (label, key, min, max, step, unit, why) => {
    const inp = el("input", { type: "range", min, max, step, value: tg[key], "aria-label": label });
    const o = el("output", { text: `${tg[key]} ${unit}` });
    inp.addEventListener("input", () => { o.textContent = `${inp.value} ${unit}`; });
    inp.dataset.key = key;
    box.append(param(label, inp, o, why));
    return inp;
  };
  const inputs = [
    mk("Bass lift", "bassDb", 0, 15, 0.5, "dB", "Cars mask bass with road noise; listeners chose about +8 to +13 dB in studies."),
    mk("Bass corner", "bassHz", 40, 200, 5, "Hz"),
    mk("Treble tilt", "tiltDbPerOct", -3, 1, 0.25, "dB/oct", "Above 1 kHz. Negative is smoother and less fatiguing."),
  ];
  box.append(el("button", { type: "button", text: "Re-tune to this target", onclick: () => {
    const cmd = { action: "target" };
    inputs.forEach((i) => { cmd[i.dataset.key] = +i.value; });
    send(cmd);
  } }));
}

const STEPS = [
  ["Check", "Listen to each speaker alone (Solo, left panel). Every one plays, none buzzes, levels roughly even."],
  ["Crossovers", "Each driver plays only where it is good and safe. Check the EQ view in the monitor."],
  ["Time and phase", "Delay trims so arrivals line up at your seat (monitor: arrival order). Then fine-tune the delay or polarity at each crossover until the summation chart shows no dip there."],
  ["Levels", "Trim each speaker so the voice sits in the middle of the dash with pink noise on FL + FR, correlated."],
  ["EQ", "Cut the peaks that stand above the target in the response chart, broad above 300 Hz and narrow below. Check that your cut helps at every seat, not just one."],
  ["Target", "Set the tonal balance you like, then re-tune. Compare A, B and C at the same loudness."],
  ["Listen", "Music you know well. Centre image, stage height, width, bass punch without boom, no harshness. Iterate."],
];
function renderLearn() {
  const ol = clear($("learnSteps"));
  for (const [h, t] of STEPS) ol.append(el("li", {}, el("b", { text: h + ": " }), t));
}

function libraryOptions(slot) {
  const opts = [];
  for (const [name, m] of Object.entries(S.library)) {
    const ok = !slot.allowedKinds || slot.allowedKinds.includes(m.kind);
    opts.push(el("option", { value: name, text: `${name} · ${m.kind} ${m.fMinHz}–${m.fMaxHz} Hz${ok ? "" : " (not listed for this slot)"}` }));
  }
  return opts;
}

function renderSlotPanel() {
  const panel = clear($("slotPanel"));
  const slot = S.slots.find((s) => s.id === selected);
  if (!slot) {
    panel.append(el("p", { class: "hint", text: "Select a speaker or an empty slot on the plan, or a free slot below." }));
    return;
  }
  panel.append(el("h3", { text: slot.id }));
  const dl = el("dl");
  const add = (k, v) => dl.append(el("dt", { text: k }), el("dd", { text: v }));
  add("Type of slot", slot.free ? "free (mount anywhere)" : "fixed connector");
  add("Channel group", slot.group || "assigned after locating");
  if (slot.pos) add("Position", slot.pos.map((v) => v.toFixed(2)).join(", ") + " m (x fwd, y right, z up)");
  if (slot.allowedKinds) add("Intended for", slot.allowedKinds.join(", "));
  if (slot.module) add("Module", `${slot.module.model} · ${slot.module.kind} · ${slot.module.fMinHz}–${slot.module.fMaxHz} Hz`);
  if (slot.location) add("Located", `±${(slot.location.uncertaintyM * 100).toFixed(0)} cm · ${slot.location.reason}${slot.location.confident ? "" : " (uncertain: bass module)"}`);
  panel.append(dl);

  const select = el("select", { "aria-label": "Module" }, ...libraryOptions(slot));
  const row = el("div", { class: "row" }, select);
  if (slot.free) {
    const z = el("input", { type: "number", min: 0.2, max: 1.25, step: 0.05, value: slot.pos ? slot.pos[2].toFixed(2) : "1.00", "aria-label": "Mounting height (m)", style: "width:80px" });
    row.append(el("label", { class: "hint" }, "height m ", z));
    row.append(el("button", { type: "button", text: slot.module ? "Move / replace…" : "Place on plan…", onclick: () => {
      placing = { slot: slot.id, module: select.value, z: +z.value };
      renderPlan();
    } }));
  } else {
    row.append(el("button", { type: "button", text: slot.module ? "Replace" : "Plug in",
      onclick: () => send({ action: "attach", slot: slot.id, module: select.value }) }));
  }
  if (slot.module) row.append(el("button", { type: "button", text: "Unplug", onclick: () => send({ action: "detach", slot: slot.id }) }));
  panel.append(row);
}

function renderFree() {
  const box = clear($("freeSlots"));
  for (const slot of S.slots.filter((s) => s.free)) {
    const status = slot.module
      ? `${slot.module.model} → ${slot.group || "?"}${slot.location ? ` (${slot.location.reason})` : ""}`
      : "empty";
    box.append(el("div", { class: "free-row" },
      el("strong", { text: slot.id }), el("span", { class: "hint", text: status }),
      el("button", { type: "button", text: "Select", onclick: () => select(slot.id) })));
  }
}

function renderSolo() {
  const box = clear($("soloList"));
  const solo = new Set(S.settings.solo), muted = new Set(S.settings.mutedOutputs);
  const playing = S.slots.filter((s) => s.playing);
  for (const s of playing) {
    const toggle = (set, id) => { set.has(id) ? set.delete(id) : set.add(id); };
    box.append(
      el("span", { class: "key-dot", style: `background:var(${typeColor(s.module.kind)})` }),
      el("span", { text: `${s.id} · ${s.module.kind}` }),
      el("button", { type: "button", text: "S", title: "Solo", "aria-pressed": String(solo.has(s.id)), onclick: () => {
        toggle(solo, s.id); send({ action: "solo", solo: [...solo], muted: [...muted] });
      } }),
      el("button", { type: "button", text: "M", title: "Mute", "aria-pressed": String(muted.has(s.id)), onclick: () => {
        toggle(muted, s.id); send({ action: "solo", solo: [...solo], muted: [...muted] });
      } }),
    );
  }
  if (solo.size || muted.size) {
    box.append(el("span"), el("button", { type: "button", text: "Clear solo / mute", onclick: () => send({ action: "solo", solo: [], muted: [] }) }), el("span"), el("span"));
  }
}

function renderMetrics() {
  const box = clear($("metrics"));
  if (!S.metrics.length) { box.append(el("p", { class: "hint", text: "No calibration (safe default only)." })); return; }
  const t = el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Preset" }), el("th", { text: "Seat" }),
    el("th", { text: "Safe default" }), el("th", { text: "Calibrated" }))));
  const tb = el("tbody");
  for (const m of S.metrics) {
    tb.append(el("tr", {}, el("td", { text: m.preset }), el("td", { text: m.seat }),
      el("td", { text: m.before.toFixed(1) }), el("td", { text: m.after.toFixed(1) })));
  }
  t.append(tb);
  box.append(t);
}

function renderAcoustics() {
  const box = clear($("acoustics"));
  const a = S.acoustics;
  if (!a) return;
  box.append(el("p", { class: "hint", text: `${a.volume_m3} m³ · ${a.surface_m2} m² of surfaces · first mode ${a.first_modes[0][0]} Hz` }));
  const t = el("table");
  t.append(el("tr", {}, el("th", { text: "Octave" }), ...a.bands_hz.map((b) => el("th", { text: b >= 1000 ? `${b / 1000}k` : `${b}` }))));
  t.append(el("tr", {}, el("td", { text: "T60 ms" }), ...a.t60_s.map((v) => el("td", { text: (v * 1000).toFixed(0) }))));
  t.append(el("tr", {}, el("td", { text: "absorption" }), ...a.mean_alpha.map((v) => el("td", { text: v.toFixed(2) }))));
  box.append(t);
}

function renderIssues() {
  const ul = clear($("issues"));
  const order = { error: 0, warning: 1, info: 2 };
  for (const i of [...S.issues].sort((a, b) => order[a.level] - order[b.level])) {
    ul.append(el("li", {}, el("span", { class: `lvl lvl-${i.level}`, text: i.level }),
      el("span", { text: `${i.where ? i.where + ": " : ""}${i.message}` })));
  }
}

// ---- listening test ---------------------------------------------------------------------------------
const blindSetup = { mode: "abx", tunes: ["default", "calibrated"], trials: 10 };

function renderBlind() {
  const box = clear($("blindBox"));
  const b = S.blind;
  const name = (t) => `${TUNE_LABEL[t]} (${({ default: "A", calibrated: "B", manual: "C" })[t]})`;
  if (!b) {
    const avail = ["default", "calibrated", "manual"].filter((t) => S.tunes.includes(t));
    blindSetup.tunes = blindSetup.tunes.filter((t) => avail.includes(t));
    const modeSeg = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Test type" });
    seg(modeSeg, [{ value: "abx", label: "ABX: can I hear a difference?" }, { value: "preference", label: "Blind preference: which do I like?" }],
      blindSetup.mode, (v) => { blindSetup.mode = v; blindSetup.trials = v === "abx" ? 10 : 6; renderBlind(); });
    const picks = el("div", { style: "display:flex;gap:14px;flex-wrap:wrap" }, ...avail.map((t) => {
      const cb = el("input", { type: "checkbox", id: `bt-${t}` });
      cb.checked = blindSetup.tunes.includes(t);
      cb.addEventListener("change", () => {
        blindSetup.tunes = cb.checked ? [...new Set([...blindSetup.tunes, t])] : blindSetup.tunes.filter((x) => x !== t);
        renderBlind();
      });
      return el("label", { for: `bt-${t}`, style: "display:flex;gap:6px;align-items:center" }, cb, name(t));
    }));
    const trials = el("input", { type: "number", min: 1, max: 40, value: blindSetup.trials, style: "width:64px", "aria-label": "Trials" });
    trials.addEventListener("change", () => { blindSetup.trials = Math.max(1, Math.min(40, +trials.value || 1)); });
    const need = blindSetup.mode === "abx" ? 2 : null;
    const n = blindSetup.tunes.length;
    const ok = blindSetup.mode === "abx" ? n === 2 : n >= 2 && n <= 3;
    const start = el("button", { type: "button", class: "primary", text: "Start blind test", disabled: !ok,
      onclick: () => send({ action: "blindStart", mode: blindSetup.mode, tunes: blindSetup.tunes, trials: blindSetup.trials }) });
    if (!ok) start.setAttribute("disabled", "");
    box.append(
      modeSeg,
      el("div", { style: "display:flex;gap:18px;align-items:center;flex-wrap:wrap" },
        el("span", { class: "hint", text: need ? "Compare two tunes:" : "Compare two or three tunes:" }), picks,
        el("label", { style: "display:flex;gap:6px;align-items:center" }, "Trials", trials), start),
      el("p", { class: "why", text: blindSetup.mode === "abx"
        ? "Each trial: listen to A, B and X (X is secretly A or B), then say which one X is. Ten or more trials tell skill from luck. Use pink noise for tonal differences, music you know for everything else."
        : "Each trial the tunes come back as X, Y, Z in a new random order. Listen, pick the one you prefer. A consistent favourite across trials is a real preference; a random one means they sound alike to you." }),
      el("p", { class: "why", text: "During the test the tunes are level-matched at your seat and the Monitor is hidden, so neither loudness nor a graph can give the answer away." }));
    return;
  }
  const pct = Math.round((b.answered / b.trials) * 100);
  box.append(el("div", { class: "progress", role: "progressbar", "aria-valuenow": pct, "aria-valuemin": 0, "aria-valuemax": 100 },
    el("i", { style: `width:${pct}%` })));
  if (!b.done) {
    box.append(
      el("div", { style: "display:flex;justify-content:space-between;align-items:center" },
        el("b", { text: `Trial ${b.trial} of ${b.trials}` }),
        el("button", { type: "button", class: "ghost", text: "Stop test", onclick: () => send({ action: "blindStop" }) })),
      el("div", { class: "big" }, ...b.labels.map((l) => el("button", { type: "button", "aria-pressed": String(l === b.playing),
        title: `Listen to ${l} (key ${l})`, text: l, onclick: () => send({ action: "blindPlay", label: l }) }))),
      b.mode === "abx"
        ? el("div", { class: "answer", style: "display:flex;gap:8px;align-items:center" }, el("span", { text: "X is the same as:" }),
            ...["A", "B"].map((l) => el("button", { type: "button", class: "primary", text: l, onclick: () => send({ action: "blindAnswer", choice: l }) })))
        : el("div", { class: "answer", style: "display:flex;gap:8px;align-items:center" }, el("span", { text: "I prefer:" }),
            ...b.labels.map((l) => el("button", { type: "button", class: "primary", text: l, onclick: () => send({ action: "blindAnswer", choice: l }) }))),
      el("p", { class: "why", text: "Switch as often as you like (keys " + b.labels.join(", ") + "). Short loops of the same passage work best." }));
    return;
  }
  const r = b.result;
  const detail = b.mode === "abx"
    ? `${r.correct} of ${r.trials} correct · p = ${r.p}${r.needed !== null ? ` · ${r.needed} needed for p < 0.05` : ""}`
    : Object.entries(r.counts).map(([t, c]) => `${name(t)}: ${c}`).join(" · ") + ` · p = ${r.p}`;
  box.append(
    el("div", { class: "verdict", text: r.verdict }),
    el("div", { class: "hint", text: `${b.mode === "abx" ? `${name(r.tunes[0])} vs ${name(r.tunes[1])}` : "Blind preference"} — ${detail}` }),
    el("p", { class: "why", text: "p is the chance of doing at least this well by guessing. Below 0.05 is the usual bar; a single test can still be lucky, so repeat on another day." }),
    el("div", {}, el("button", { type: "button", class: "primary", text: "New test", onclick: () => send({ action: "blindStop" }) })));
}

// ---- controls -------------------------------------------------------------------------------------
$("preset").addEventListener("change", (e) => send({ action: "preset", preset: e.target.value }));
$("toneBass").addEventListener("change", (e) => send({ action: "tone", bassDb: +e.target.value }));
$("toneTreble").addEventListener("change", (e) => send({ action: "tone", trebleDb: +e.target.value }));
$("toneBass").addEventListener("input", (e) => { $("bassOut").textContent = `${fmtDb(+e.target.value)} dB`; });
$("toneTreble").addEventListener("input", (e) => { $("trebleOut").textContent = `${fmtDb(+e.target.value)} dB`; });
$("tuneOut").addEventListener("change", (e) => select(e.target.value));
$("manualBase").addEventListener("change", (e) => send({ action: "manualBase", base: e.target.value }));
$("resetOut").addEventListener("click", () => { const s = tuneSlot(); if (s) tuneEdit(s, "reset"); });
$("saveTune").addEventListener("click", async () => {
  const name = $("tuneName").value.trim() || "my tune";
  try { const r = await api("/api/control", { action: "saveTune", name }); $("tuneName").value = ""; toast(`Saved to ${r.path}`); } catch (err) { toast(err.message, true); }
  load();
});
$("loadTune").addEventListener("click", () => { const n = $("savedTunes").value; if (n) send({ action: "loadTune", name: n }); });
$("yaw").addEventListener("input", (e) => { $("yawOut").textContent = `${e.target.value}°`; });
$("yaw").addEventListener("change", (e) => send({ action: "headYaw", deg: +e.target.value }));

document.addEventListener("keydown", (e) => {
  if (e.target.matches("input, select, textarea")) return;
  if (e.key === "Escape") { placing = null; selected = null; renderPlan(); renderSlotPanel(); return; }
  const slot = S && S.slots.find((s) => s.id === selected && s.playing);
  if (!slot) return;
  const solo = new Set(S.settings.solo), muted = new Set(S.settings.mutedOutputs);
  if (e.key === "s" || e.key === "S") { solo.has(slot.id) ? solo.delete(slot.id) : solo.add(slot.id); }
  else if (e.key === "m" || e.key === "M") { muted.has(slot.id) ? muted.delete(slot.id) : muted.add(slot.id); }
  else return;
  send({ action: "solo", solo: [...solo], muted: [...muted] });
});

window.addEventListener("resize", () => S && renderPlan());
window.addEventListener("themechange", () => S && render());


connect({
  onFrame: (f) => { liveFrame = f; connected = true; transport.live(f, true); liveProgram(f); },
  onRev: () => load(),
  onStatus: (ok) => { connected = ok; transport.live(liveFrame, ok); },
});
load();

// ---- listening conditions -------------------------------------------------------------------------
let condTimer = null;
const later = (cmd) => { clearTimeout(condTimer); condTimer = setTimeout(() => send(cmd), 120); };

// Small log-frequency plot: lines = [{ vals, color, width, dash, label }], freqs shared or per line.
function condPlot(lines, { lo = -12, hi = 12, ticks = [-12, -6, 0, 6, 12], unit = "dB", fLo = 20, fHi = 20000, xticks = [50, 200, 1000, 5000] } = {}) {
  const node = svg("svg", { class: "cond-plot", role: "img" });
  requestAnimationFrame(() => {
    const W = node.clientWidth || 300, L = 30, R = 6, B = 18;
    // Legend first: it wraps onto as many rows as the width needs, and the plot starts below it.
    const items = [];
    let lx0 = L + 34 + (unit.length > 2 ? 22 : 0), row = 0;
    for (const ln of lines) {
      if (!ln.vals || !ln.label) continue;
      const w = 22 + ln.label.length * 5.6;
      if (lx0 + w > W - R && lx0 > L + 40) { row += 1; lx0 = L; }
      items.push({ ln, x: lx0, y: 7 + 12 * row });
      lx0 += w;
    }
    const T = 20 + 12 * row, H = (node.clientHeight || 140) + 12 * row;
    node.style.height = `${H}px`;
    node.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const pw = W - L - R, ph = H - T - B;
    const x = (f) => L + (Math.log10(Math.max(fLo, Math.min(fHi, f)) / fLo) / Math.log10(fHi / fLo)) * pw;
    const y = (v) => T + ((hi - Math.max(lo, Math.min(hi, v))) / (hi - lo)) * ph;
    const axis = svg("g", { class: "axis" }, node);
    for (const t of ticks) {
      svg("line", { x1: L, x2: W - R, y1: y(t), y2: y(t), class: t === 0 && lo < 0 ? "baseline" : "gridline" }, axis);
      svg("text", { x: L - 4, y: y(t) + 3, "text-anchor": "end", text: `${t > 0 && lo < 0 ? "+" : ""}${t}` }, axis);
    }
    for (const t of xticks) svg("text", { x: x(t), y: H - 4, "text-anchor": "middle", text: t >= 1000 ? `${t / 1000}k` : `${t}` }, axis);
    svg("text", { x: W - R, y: H - 4, "text-anchor": "end", text: "Hz" }, axis);
    svg("text", { x: 2, y: 10, text: unit }, axis);
    for (const ln of lines) {
      if (!ln.vals) continue;
      const d = ln.vals.map((v, i) => `${i ? "L" : "M"}${x(ln.freqs[i]).toFixed(1)},${y(v).toFixed(1)}`).join("");
      svg("path", { d, fill: "none", stroke: ln.color, "stroke-width": ln.width || 2, "stroke-dasharray": ln.dash || null, "stroke-linejoin": "round" }, node);
    }
    for (const it of items) {
      svg("line", { x1: it.x, x2: it.x + 12, y1: it.y, y2: it.y, stroke: it.ln.color, "stroke-width": 2, "stroke-dasharray": it.ln.dash || null }, node);
      svg("text", { x: it.x + 15, y: it.y + 3, class: "legend", text: it.ln.label }, node);
    }
  });
  return node;
}

function renderConditions() {
  const box = clear($("condBox"));
  const L = S.listening;
  if (!L) return;
  const busy = !!S.busy;

  // Head
  const head = el("div", {}, el("h3", { text: "Head (HRTF)" }));
  const hs = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Head model" });
  seg(hs, L.head.options.map((o) => ({ value: o.id, label: o.id === "sadie" ? "Measured KEMAR" : "Model" })), L.head.id,
    (v) => { if (v !== L.head.id) send({ action: "hrtf", hrtf: v }); });
  hs.querySelectorAll("button").forEach((b, i) => { if (!L.head.options[i].available || busy) b.disabled = true; });
  head.append(hs, el("p", { class: "cond-fact", text: L.head.name }),
    el("p", { class: "why", text: L.head.id === "sadie"
      ? "8 802 directions measured on a KEMAR manikin (SADIE II, University of York). Real pinna notches: better front/back and height cues."
      : "A sphere with ear-shadow and pinna echoes. Fast and smooth, but front/back and height are vaguer than with a measured head." }));

  // Headphones
  const hp = el("div", {}, el("h3", { text: "Your headphones" }));
  const sel = el("select", { "aria-label": "Headphone correction" });
  for (const o of L.headphone.options) sel.append(el("option", { value: o.id, text: o.name }));
  sel.value = L.headphone.id;
  sel.addEventListener("change", () => send({ action: "headphone", id: sel.value }));
  const prof = L.headphone.profile;
  hp.append(sel,
    condPlot([{ freqs: L.headphone.freqs, vals: L.headphone.curveDb, color: "var(--series-3)", label: "correction" }], { lo: -18, hi: 6, ticks: [-18, -12, -6, 0, 6] }),
    el("p", { class: "cond-fact" }, prof.bands.length ? `${prof.bands.length} filters · preamp ` : "No correction", prof.bands.length ? el("b", { text: `${fmtDb(prof.preampDb)} dB` }) : null),
    el("p", { class: "why", text: prof.target === "diffuse-field"
      ? "Makes the headphones diffuse-field flat, which is what the binaural renderer expects. Recommended."
      : prof.target === "harman" ? "AutoEQ's Harman target adds its own bass lift on top of the car's. For comparison only."
      : "Your headphones' own colour is added to everything you hear." }));

  // Loudness
  const ld = L.loudness;
  const loud = el("div", {}, el("h3", { text: "Loudness" }));
  const ls = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Loudness compensation" });
  seg(ls, [{ value: false, label: "Off" }, { value: true, label: "On" }], ld.on, (v) => send({ action: "loudness", on: v }));
  const ref = el("input", { type: "range", min: 60, max: 90, step: 1, value: ld.refPhon, "aria-label": "Reference level" });
  const refOut = el("output", { text: `${ld.refPhon} phon` });
  ref.addEventListener("input", () => { refOut.textContent = `${ref.value} phon`; later({ action: "loudness", refPhon: +ref.value }); });
  const at = (f) => { const i = ld.freqs.findIndex((x) => x >= f); return ld.targetDb[Math.max(0, i)]; };
  loud.append(ls, param("Voiced at", ref, refOut),
    condPlot([{ freqs: ld.freqs, vals: ld.targetDb, color: "var(--text-secondary)", width: 1.5, dash: "4 3", label: "ISO 226" },
              { freqs: ld.freqs, vals: ld.on ? ld.curveDb : null, color: "var(--series-1)", label: "filter" }],
             { lo: -6, hi: 24, ticks: [-6, 0, 6, 12, 18, 24] }),
    el("p", { class: "cond-fact" }, "Now ≈ ", el("b", { text: `${Math.round(ld.phonNow)} phon` }), " · needs ", el("b", { text: `${fmtDb(at(50))} dB` }), " at 50 Hz",
      ld.on && ld.fitErrorDb != null ? ` · fit within ${ld.fitErrorDb} dB` : ""),
    el("p", { class: "why", text: "Quiet music loses bass to the ear, not the speakers. This adds back what ISO 226 says you lose below the level the tune was voiced at." }));

  // Drive
  const dv = L.drive;
  const drive = el("div", {}, el("h3", { text: "Driving" }));
  const sp = el("input", { type: "range", min: 0, max: 200, step: 5, value: dv.speedKmh, "aria-label": "Speed" });
  const spOut = el("output", { text: `${dv.speedKmh} km/h` });
  sp.addEventListener("input", () => { spOut.textContent = `${sp.value} km/h`; later({ action: "drive", speedKmh: +sp.value }); });
  const ns = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Road noise" });
  seg(ns, [{ value: false, label: "Silent" }, { value: true, label: "Hear noise" }], dv.noise, (v) => send({ action: "drive", noise: v }));
  const cab = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Cabin" });
  seg(cab, Object.keys(dv.cabins).map((k) => ({ value: k, label: `${k[0].toUpperCase()}${k.slice(1)}` })), dv.cabin, (v) => send({ action: "drive", cabin: v }));
  const sd = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Speed-dependent volume" });
  seg(sd, dv.sdvcOptions.map((k) => ({ value: k, label: k === "medium" ? "Med" : `${k[0].toUpperCase()}${k.slice(1)}` })), dv.sdvc, (v) => send({ action: "drive", sdvc: v }));
  const lines = dv.bandsDb ? [
    { freqs: dv.bands, vals: dv.bandsDb.total, color: "var(--text-primary)", label: "total" },
    { freqs: dv.bands, vals: dv.bandsDb.road, color: "var(--series-2)", width: 1.5, label: "road" },
    { freqs: dv.bands, vals: dv.bandsDb.tyre, color: "var(--series-4)", width: 1.5, label: "tyre" },
    { freqs: dv.bands, vals: dv.bandsDb.wind, color: "var(--series-1)", width: 1.5, label: "wind" }] : [];
  const vol = L.volume;
  drive.append(param("Speed", sp, spOut),
    el("div", { class: "param" }, el("span", { text: "Noise" }), ns, el("span")),
    el("div", { class: "param" }, el("span", { text: "Cabin" }), cab, el("span")),
    el("div", { class: "param" }, el("span", { text: "Speed volume" }), sd, el("span")),
    condPlot(lines, { lo: 10, hi: 80, ticks: [20, 40, 60, 80], unit: "dB SPL" }),
    el("p", { class: "cond-fact" }, dv.laeq != null ? el("b", { text: `${dv.laeq} dB(A)` }) : "No noise", dv.laeq != null ? " at your ears" : " when parked",
      vol.speedOffsetDb ? " · volume " : "", vol.speedOffsetDb ? el("b", { text: `${fmtDb(vol.speedOffsetDb)} dB` }) : null),
    el("p", { class: "why", text: "Road and tyre noise rise about 10 dB per doubling of speed, wind about 18 dB, so wind takes over on the motorway. Hear how bass and quiet detail vanish: that is why car targets lift the bass." }));

  box.append(head, hp, loud, drive);
  paintRanges(box);
}

// ---- programme and alerts --------------------------------------------------------------------------
const SIDE = { collision: ["left", "right"] };

const fmtLvl = (v) => (v <= -200 ? "silent" : `${v.toFixed(1)} dB`);

function renderDsp() {
  const box = clear($("dspBox"));
  const D = S.dsp;
  if (!D) return;
  const busy = !!S.busy;

  // Which arithmetic runs the graph
  const core = el("div", {}, el("h3", { text: "Signal processor" }));
  const sel = el("select", { "aria-label": "DSP arithmetic" });
  for (const c of D.cores) sel.append(el("option", { value: c.id, text: c.label, selected: c.id === D.core ? "" : null }));
  if (D.nativeReason) sel.querySelectorAll("option").forEach((o) => { if (o.value !== "python") o.disabled = true; });
  sel.addEventListener("change", () => send({ action: "dspCore", core: sel.value }));
  core.append(param("Arithmetic", sel, el("span")));
  if (D.nativeReason) core.append(el("p", { class: "why", text: `The C++ core is not available: ${D.nativeReason}` }));
  const lis = el("button", { type: "button", class: "toggle", "aria-pressed": String(D.errorListen),
    text: D.errorListen ? "Stop listening to the error" : "Listen to the error (+60 dB)",
    disabled: D.core === "python" || D.core === "f64" ? "" : null,
    onclick: () => send({ action: "errorListen", on: !D.errorListen }) });
  core.append(lis);
  core.append(el("p", { class: "why", text: D.errorListen
    ? "You hear only what the chosen arithmetic gets wrong, 60 dB louder: (chip output − 64-bit reference). Plain fixed point rumbles on the subwoofer; error feedback turns that into faint hiss."
    : "Car DSP chips run in 32-bit float or 24/28-bit fixed point, in blocks of 32–64 samples. Pick one to hear the tune exactly as it would run there. Low filters are the hard case: their coefficients sit very close to 1, so rounding turns into low-frequency noise." }));
  const run = el("button", { type: "button", text: "Measure precision and timing", disabled: busy ? "" : null,
    onclick: () => send({ action: "precision" }) });
  core.append(run);
  if (D.precision) {
    const t = el("table", { class: "mini" });
    t.append(el("tr", {}, ...["Arithmetic", "Worst error", "Min SNR", "Idle noise", "Filter shape"].map((h) => el("th", { text: h }))));
    for (const [m, r] of Object.entries(D.precision.modes)) {
      t.append(el("tr", {}, el("td", { text: m }), el("td", { text: `${fmtLvl(r.worstErrorDb)} (${r.worstOutput})` }),
        el("td", { text: `${r.minSnrDb.toFixed(0)} dB` }), el("td", { text: fmtLvl(r.idleDb) }), el("td", { text: `±${r.coefDb} dB` })));
    }
    core.append(el("div", { class: "table-scroll" }, t), el("p", { class: "why", text: `Error relative to full scale, ${D.precision.signal}. Filter shape: largest change of any speaker's filter response (in its pass band) from rounding the coefficients.` }));
    const tm = D.precision.timing;
    if (tm) core.append(el("p", { class: "cond-fact", text: `C++ core, ${tm.outputs} outputs, ${tm.arithmetic}: ` +
      Object.entries(tm.blocks).map(([n, b]) => `${n}-sample blocks ${b.us} µs (${b.loadPct}% of real time, ${b.latencyMs} ms buffer latency)`).join(" · ") }));
  }
  box.append(core);

  // Crossover phase and several subwoofers
  const xo = el("div", {}, el("h3", { text: "Crossovers and bass" }));
  const ph = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Crossover phase" });
  seg(ph, [{ value: false, label: "Minimum phase (IIR)" }, { value: true, label: "Linear phase (FIR)" }], D.linearPhase.on,
    (v) => send({ action: "crossoverPhase", linear: v }));
  xo.append(ph, el("p", { class: "why", text: D.linearPhase.on
    ? `Crossovers at ${D.linearPhase.minHz} Hz and above are linear-phase FIR filters (${D.linearPhase.taps} taps): the tweeter and midrange parts of each sound leave together. Costs ${D.linearPhase.latencyMs} ms of latency on every speaker.`
    : "Linkwitz-Riley crossovers: flat when summed, but the phase turns by 360° around each crossover. Linear phase removes that at the cost of a few ms of latency." }));
  const presets = Object.entries(D.bass || {});
  if (presets.length) {
    for (const [p, r] of presets) {
      xo.append(el("p", { class: "cond-fact" }, el("b", { text: `${Object.keys(r.subs).length} subwoofers, preset ${p}: ` }),
        `seat-to-seat bass spread ${r.spreadBeforeDb} → ${r.spreadAfterDb} dB`,
        el("span", { class: "why", text: " · " + Object.entries(r.subs).map(([s, v]) => `${s} ${v.delayMs >= 0 ? "+" : ""}${v.delayMs} ms ${v.gainDb} dB${v.polarity < 0 ? " inverted" : ""}`).join(" · ") })));
    }
  } else {
    xo.append(el("p", { class: "why", text: "With two or more subwoofers the calibration tunes them together for even bass at every seat. Plug a second sub-250 into a free slot (or load examples/installs/sedan-multisub.yaml) to see it." }));
  }
  box.append(xo);

  // Bass from small speakers
  const B = S.smallBass;
  if (B) {
    const sb = el("div", {}, el("h3", { text: "Bass from small speakers" }));
    sb.append(el("button", { type: "button", class: "toggle", "aria-pressed": String(B.dynamic),
      text: B.dynamic ? "Dynamic bass EQ on" : "Dynamic bass EQ off", onclick: () => send({ action: "smallBass", dynamic: !B.dynamic }) }));
    sb.append(el("p", { class: "why", text: B.dynamic
      ? `When a bass note would push a cone past 80% of its excursion limit, a low shelf cuts only the bass, then recovers in about 0.3 s. The voice keeps its level. The Monitor shows the cut per speaker. ${B.excursionModels.length} speakers have an excursion model.`
      : "Off: the excursion limiter works alone, so a loud bass note turns the whole speaker down, voice included (pumping), and it keeps a wider margin (75% of xmax)." }));
    const vch = Object.entries(B.virtualChannels);
    sb.append(el("button", { type: "button", class: "toggle", "aria-pressed": String(B.virtual),
      text: B.virtual ? "Virtual bass on (where needed)" : "Virtual bass off", onclick: () => send({ action: "smallBass", virtual: !B.virtual }) }));
    const lvl = el("input", { type: "range", min: -12, max: 3, step: 0.5, value: B.levelDb, "aria-label": "Virtual bass level" });
    lvl.addEventListener("change", () => send({ action: "smallBass", levelDb: +lvl.value }));
    sb.append(param("Harmonics", lvl, el("span", { class: "num", style: "white-space:nowrap", text: `${B.levelDb > 0 ? "+" : ""}${B.levelDb} dB` })));
    const fmin = vch.length ? Math.round(Math.min(...vch.map(([, f]) => f))) : 0;
    const allCh = B.lowestHz !== null && B.lowestHz > B.coveredHz;     // every channel lacks low speakers
    sb.append(el("p", { class: "why", text: vch.length
      ? `${allCh ? "No speaker in this car" : `Nothing on ${vch.map(([c]) => c).join(", ")}`} plays below ${fmin} Hz, so for notes lower than that the 2nd–4th harmonics are added: the ear hears the missing fundamental (you hear the pitch, but won't feel it). Channels a subwoofer or woofer covers are never touched.`
      : `Every channel reaches ${B.coveredHz} Hz or lower here (a subwoofer or woofers cover the bass), so virtual bass has nothing to do and the sound is untouched. Load examples/installs/sedan-entry.yaml (four 100 mm coaxials, no sub) to hear it.` }));
    box.append(sb);
  }

  // Robustness
  const rb = el("div", {}, el("h3", { text: "Does the tune hold up?" }));
  rb.append(el("button", { type: "button", text: "Check moved seats and passengers", disabled: busy ? "" : null,
    onclick: () => send({ action: "robustness" }) }));
  const R = D.robustness;
  if (R) {
    const seats = Object.keys(Object.values(R.conditions)[0].seats);
    const t = el("table", { class: "mini" });
    const short = { driver: "Driver", passenger: "Pass.", rearLeft: "Rear L", rearRight: "Rear R" };
    t.append(el("tr", {}, el("th", { text: "Condition" }), ...seats.map((s) => el("th", { text: short[s] || s }))));
    for (const c of Object.values(R.conditions)) {
      t.append(el("tr", {}, el("td", { text: c.label }), ...seats.map((s) => {
        const v = c.seats[s];
        return el("td", { class: v.calibrated < v.default ? "" : "bad", text: `${v.default.toFixed(1)} → ${v.calibrated.toFixed(1)}` });
      })));
    }
    rb.append(el("div", { class: "table-scroll" }, t), el("p", { class: "why", text: `Deviation from the target, dB RMS (40 Hz–12 kHz), safe default → calibrated. ` +
      `${R.calibratedAlwaysBetter ? "The tune beats the default everywhere" : "Somewhere the tune is worse than the default"}; ` +
      `the worst change from the as-calibrated condition is ${R.worstDegradationDb >= 0 ? "+" : ""}${R.worstDegradationDb} dB.` }));
  } else {
    rb.append(el("p", { class: "why", text: "Recomputes every seat with listeners moved 6–10 cm and with passengers added, and compares the tune with the safe default there. A tune that fits one point too closely gets worse a few centimetres away." }));
  }
  box.append(rb);
}

function renderProgram() {
  const box = clear($("progBox"));
  const P = S.program, A = S.alerts;
  if (!P || !A) return;
  const kind = S.settings.source.kind;

  // Programme
  const prog = el("div", {}, el("h3", { text: "Programme" }));
  const src = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Programme" });
  seg(src, [{ value: "scene", label: "Stereo scene" }, { value: "immersive", label: "Immersive 7.1.4" }, { value: "file", label: "File…" }],
    kind, (v) => {
      if (v === "file") {
        const demo = (P.demoFiles || []).find((f) => f.endsWith(".ec3")) || "";
        const p = prompt("Path to an audio file: WAV, FLAC, or Dolby Digital / Digital Plus / TrueHD (.ac3, .ec3, .mkv, .mp4, .thd)." + (demo ? " The demo's Dolby Digital Plus 5.1 encode is filled in." : ""), demo);
        if (p) send({ action: "source", kind: "file", path: p.trim().replace(/^"|"$/g, "") });
      }
      else send({ action: "source", kind: v });
    });
  prog.append(src);
  const stereo = kind === "scene" || (kind === "file" && P.media && P.media.upmixed);
  if (P.media) {
    const m = P.media;
    prog.append(el("p", { class: "cond-fact" }, el("b", { text: m.path }), ` · ${m.codec_name} · `, el("b", { text: m.layout }),
      ` · ${m.seconds.toFixed(0)} s`),
      m.labels && m.labels.length > 2 ? el("p", { class: "why", text: `Channels: ${m.labels.join(" ")}` }) : null,
      ...m.notes.map((n) => el("p", { class: "why", text: n })));
  }
  if (stereo) {
    const um = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Upmix" });
    seg(um, [{ value: "stereo", label: "Stereo only" }, { value: "matrix", label: "Matrix" }, { value: "spatial", label: "Spatial" }],
      P.upmix.mode, (v) => send({ action: "upmix", mode: v }));
    prog.append(el("div", { class: "param" }, el("span", { text: "Upmix" }), um, el("span")));
    if (P.upmix.mode === "spatial") {
      for (const [k, label] of [["centre", "Centre"], ["surround", "Surround"]]) {
        const r = el("input", { type: "range", min: 0, max: 100, step: 5, value: Math.round(P.upmix[k] * 100), "aria-label": label });
        const o = el("output", { text: `${Math.round(P.upmix[k] * 100)}%` });
        r.addEventListener("input", () => { o.textContent = `${r.value}%`; later({ action: "upmix", [k]: r.value / 100 }); });
        prog.append(param(label, r, o));
      }
      prog.append(el("div", { id: "upmixBars", class: "upmix-bars" }));
    }
    prog.append(el("p", { class: "why", text: P.upmix.mode === "spatial"
      ? `Splits each frequency into direct sound and ambience. Direct sound between the speakers moves to the centre, so the voice stays in the middle from every seat; ambience goes to the doors, roof and headrests. Adds ${P.latencyMs ?? 5.3} ms.`
      : P.upmix.mode === "matrix" ? "A passive matrix: some of L+R to the centre, delayed L−R behind. It spreads the sound but does not steer it: a hard-left guitar also leaks to the centre."
      : "Only the front left and right speakers play. Each seat hears the nearer side louder and earlier." }));
  }
  if (kind === "immersive") {
    const ls = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Render layout" });
    seg(ls, P.layouts.map((l) => ({ value: l, label: l })), P.layout, (v) => send({ action: "layout", layout: v }));
    prog.append(el("div", { class: "param" }, el("span", { text: "Render to" }), ls, el("span")),
      el("div", { class: "obj-wrap" }, svg("svg", { id: "objPlot", class: "obj-plot", viewBox: "-1.35 -1.35 2.7 2.7", role: "img", "aria-label": "Object positions, top view" })),
      el("p", { class: "why", text: "A bed of 7.1.4 channels plus six moving objects with x, y, z positions, rendered live to the layout you pick, the way a Dolby Atmos renderer does. Drop to 5.1 or 2.0 to hear what a channel-based mix loses; the car's speakers then play the result." }));
  }
  if (!stereo && kind !== "immersive" && !P.media) prog.append(el("p", { class: "why", text: "Pick the stereo scene to hear the upmixer, or the immersive demo to hear object rendering." }));

  // Alerts
  const al = el("div", {}, el("h3", { text: "Alerts" }));
  const btns = el("div", { class: "alert-btns" });
  for (const k of A.kinds) {
    const playing = A.playing.find((p) => p.id === k.id);
    if (SIDE[k.id]) {
      for (const side of SIDE[k.id]) btns.append(el("button", { type: "button", class: "btn small" + (k.safety ? " warn" : ""), text: `${k.name} ${side === "left" ? "◀" : "▶"}`,
        onclick: () => send({ action: "alert", kind: k.id, side }) }));
    } else if (k.loop) {
      btns.append(el("button", { type: "button", class: "btn small", "aria-pressed": String(!!playing), text: playing ? `${k.name} · on` : k.name,
        onclick: () => send({ action: "alert", kind: k.id, stop: !!playing }) }));
    } else {
      btns.append(el("button", { type: "button", class: "btn small" + (k.safety ? " warn" : ""), text: k.name, onclick: () => send({ action: "alert", kind: k.id }) }));
    }
  }
  const lv = el("input", { type: "range", min: -40, max: -6, step: 1, value: A.levelDb, "aria-label": "Alert level" });
  const lvo = el("output", { text: `${A.levelDb} dBFS` });
  lv.addEventListener("input", () => { lvo.textContent = `${lv.value} dBFS`; later({ action: "alertLevel", db: +lv.value }); });
  const routes = el("ul", { class: "alert-routes" });
  for (const [z, r] of Object.entries(A.routes)) routes.append(el("li", {}, el("b", { text: `${z}: ` }), r.outputs.map((o) => o.slice(2)).join(", ") || "none"));
  al.append(btns, param("Level", lv, lvo), el("div", { id: "alertLive", class: "alert-live" }),
    el("h4", { text: "Where they play" }), routes,
    el("p", { class: "why", text: "Alerts join after volume, mute and solo, so they play even when the music is off, and before the speaker protection, so they cannot hurt a driver. Speakers are picked from those fitted now: remove one and the alert moves. A collision warning interrupts a navigation prompt, which waits and is then repeated from the start (ISO 15006)." }));

  box.append(prog, al);
  paintRanges(box);
  liveProgram(liveFrame);
}

function liveProgram(f) {
  if (!f || !S) return;
  const A = f.alerts, P = f.program;
  const live = $("alertLive");
  if (live && A) {
    clear(live).append(
      el("p", { class: "cond-fact" }, "Music ", el("b", { text: `${fmtDb(A.musicDuckDb)} dB` }),
        A.playing.length ? " · " : " · no alert playing",
        ...A.playing.map((p, i) => el("span", { class: `alert-chip ${p.state}`, text: `${i ? " " : ""}${p.name}${p.side ? ` (${p.side})` : ""}: ${p.state}` }))),
      el("ul", { class: "alert-log" }, ...A.events.slice(-4).reverse().map((e) => el("li", { text: `${e.t.toFixed(1)} s · ${e.text}` }))));
  }
  const bars = $("upmixBars");
  if (bars && P && P.upmixLevels) {
    clear(bars);
    for (const [k, v] of Object.entries(P.upmixLevels)) {
      const w = Math.max(0, Math.min(100, (v + 60) / 60 * 100));
      bars.append(el("div", { class: "upmix-row" }, el("span", { text: k === "ambience" ? "Ambience" : k }),
        el("div", { class: "upmix-track" }, el("div", { class: "upmix-fill", style: `width:${w}%` })), el("span", { class: "num", text: `${v.toFixed(0)} dB` })));
    }
  }
  const plot = $("objPlot");
  if (plot && P && P.objects) {
    clear(plot);
    svg("rect", { x: -1, y: -1, width: 2, height: 2, rx: 0.12, class: "obj-cabin" }, plot);
    svg("text", { x: 0, y: -1.24, "text-anchor": "middle", class: "obj-label", text: "▲ front" }, plot);
    const spk = { "2.0": [[-1, 1], [1, 1]], "5.1": [[-1, 1], [0, 1], [1, 1], [-1, -1], [1, -1]],
      "7.1": [[-1, 1], [0, 1], [1, 1], [-1, 0], [1, 0], [-1, -1], [1, -1]] };
    spk["7.1.4"] = spk["7.1"];
    for (const [x, y] of spk[P.layout] || []) svg("rect", { x: x - 0.07, y: -y - 0.07, width: 0.14, height: 0.14, rx: 0.03, class: "obj-spk" }, plot);
    if (P.layout === "7.1.4") for (const [x, y] of [[-0.6, 0.6], [0.6, 0.6], [-0.6, -0.6], [0.6, -0.6]])
      svg("circle", { cx: x, cy: -y, r: 0.06, class: "obj-spk top" }, plot);
    P.objects.forEach((o, i) => {
      const [x, y, z] = o.pos;
      const on = o.levelDb > -60;
      const g = svg("g", { opacity: on ? 1 : 0.25 }, plot);
      svg("circle", { cx: x * 0.92, cy: -y * 0.92, r: 0.07 + 0.06 * z, class: `obj-dot s${(i % 6) + 1}` }, g);
      svg("text", { x: x * 0.92, y: -y * 0.92 - 0.12 - 0.06 * z, "text-anchor": "middle", class: "obj-label", text: o.name.split(" (")[0] }, g);
    });
  }
}

// ---- stereo imaging -------------------------------------------------------------------------------
const MODE_STYLE = {
  stereo: { label: "Stereo (front pair)", color: "var(--series-1)", shape: "circle" },
  matrix: { label: "Passive matrix", color: "var(--series-2)", shape: "square" },
  spatial: { label: "Spatial upmix (centre speaker)", color: "var(--series-3)", shape: "diamond" },
};
const SEAT_SHORT = { driver: "Driver", passenger: "Passenger", rearLeft: "Rear left", rearRight: "Rear right" };
const fmtAz = (a) => (a == null ? "–" : Math.abs(a) < 0.5 ? "0°" : `${Math.abs(a).toFixed(0)}° ${a < 0 ? "L" : "R"}`);

function dialPoint(cx, cy, r, deg) {
  const a = (deg * Math.PI) / 180;
  return [cx + r * Math.sin(a), cy - r * Math.cos(a)];
}

function marker(shape, x, y, size, color, title) {
  let m;
  if (shape === "square") m = svg("rect", { x: x - size, y: y - size, width: 2 * size, height: 2 * size, rx: 1.5 });
  else if (shape === "diamond") m = svg("path", { d: `M${x},${y - size * 1.3}L${x + size * 1.3},${y}L${x},${y + size * 1.3}L${x - size * 1.3},${y}Z` });
  else m = svg("circle", { cx: x, cy: y, r: size });
  m.setAttribute("fill", color);
  m.setAttribute("stroke", "var(--surface-1)");
  m.setAttribute("stroke-width", "2");
  m.append(svg("title", { text: title }));
  return m;
}

function imageDial(seat, row, modes) {
  const W = 220, H = 128, cx = 110, cy = 112, R = 92;
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: 190, height: Math.round((190 * H) / W), role: "img",
    "aria-label": `${SEAT_SHORT[seat] || seat}: ` + modes.map((m) => `${MODE_STYLE[m].label} ${fmtAz(row.modes[m].azimuthDeg)}`).join(", ") });
  const [x0, y0] = dialPoint(cx, cy, R, -90), [x1, y1] = dialPoint(cx, cy, R, 90);
  s.append(svg("path", { d: `M${x0},${y0}A${R},${R} 0 0 1 ${x1},${y1}`, fill: "none", stroke: "var(--axis)", "stroke-width": 1 }));
  for (const t of [-60, -30, 30, 60]) {
    const [a, b] = dialPoint(cx, cy, R - 4, t), [c, d] = dialPoint(cx, cy, R + 3, t);
    s.append(svg("line", { x1: a, y1: b, x2: c, y2: d, stroke: "var(--axis)" }));
  }
  const [fx, fy] = dialPoint(cx, cy, R + 4, 0);
  s.append(svg("line", { x1: cx, y1: cy, x2: fx, y2: fy, stroke: "var(--grid)", "stroke-dasharray": "3 3" }));
  for (const [slot, lat] of Object.entries(row.speakers)) {
    const [x, y] = dialPoint(cx, cy, R, lat);
    const d = svg("circle", { cx: x, cy: y, r: 2.5, fill: "var(--text-secondary)", opacity: 0.55 });
    d.append(svg("title", { text: `${slot}: ${fmtAz(lat)} (lateral angle)` }));
    s.append(d);
  }
  if (row.stageCentreDeg != null) {
    const [a, b] = dialPoint(cx, cy, R + 10, row.stageCentreDeg), [c, d] = dialPoint(cx, cy, R - 2, row.stageCentreDeg);
    const st = svg("line", { x1: a, y1: b, x2: c, y2: d, stroke: "var(--text-primary)", "stroke-width": 2 });
    st.append(svg("title", { text: `Stage centre (middle of the dash): ${fmtAz(row.stageCentreDeg)}` }));
    s.append(st);
  }
  modes.forEach((m, i) => {
    const az = row.modes[m].azimuthDeg;
    const [x, y] = dialPoint(cx, cy, R - 20 - i * 15, az);
    s.append(svg("line", { x1: cx, y1: cy, x2: x, y2: y, stroke: MODE_STYLE[m].color, "stroke-width": 1, opacity: 0.5 }));
    s.append(marker(MODE_STYLE[m].shape, x, y, 5, MODE_STYLE[m].color,
      `${MODE_STYLE[m].label}: ${fmtAz(az)} · spread ±${row.modes[m].spreadDeg}° · IACC ${row.modes[m].iacc}`));
  });
  s.append(svg("text", { x: 4, y: H - 4, fill: "var(--text-secondary)", "font-size": 10, text: "L" }));
  s.append(svg("text", { x: W - 10, y: H - 4, fill: "var(--text-secondary)", "font-size": 10, text: "R" }));
  return el("figure", { class: "img-dial" }, s, el("figcaption", { text: SEAT_SHORT[seat] || seat }));
}

// ---- road-noise cancellation ------------------------------------------------------------------------
function renderAnc() {
  const box = clear($("ancBox"));
  const A = S.anc;
  if (!A) return;
  const busy = !!S.busy;
  const drive = S.listening && S.listening.drive;
  const hearing = drive && drive.noise && drive.speedKmh > 0;

  const c = el("div", {}, el("h3", { text: "Cancel road noise" }));
  c.append(el("button", { type: "button", class: "toggle", "aria-pressed": String(A.on), disabled: busy ? "" : null,
    text: A.on ? "On" : "Off", onclick: () => send({ action: "anc", on: !A.on }) }));
  c.append(el("p", { class: "why", text: !A.on ? "Off: the road noise plays as it is."
    : !A.ready ? (busy ? "Simulating the controller (about 30 s)…" : "Not simulated yet.")
    : hearing ? `On at the ${SEAT_SHORT[A.seat] || A.seat}'s ears: the rumble below ~250 Hz is reduced as the simulated controller reduces it there.`
    : "On, but there is no road noise to cancel: set a speed and turn driving noise on under Listening conditions." }));
  if (A.laeq) {
    c.append(el("p", { class: "cond-fact", text: `Road noise here: ${A.laeq.off} → ${A.laeq.on} dB(A), ${A.laeq.linOff} → ${A.laeq.linOn} dB unweighted` }));
    c.append(el("p", { class: "why", text: "A-weighting discounts low frequencies, so cancellation of rumble shows far more in the unweighted level, and in how tiring a long drive is, than in dB(A)." }));
  }
  c.append(el("p", { class: "why", text: "Accelerometers on the suspension hear the tyre vibration a few milliseconds before its sound reaches the cabin. Adaptive filters turn that into anti-noise from the woofers and subwoofer, and microphones in the headliner tell the filters how well it works. Wind and airborne tyre noise are not seen by the accelerometers and stay." }));
  box.append(c);

  const r = el("div", {}, el("h3", { text: "How much quieter, and the limits" }));
  const R = A.report;
  if (!R) {
    r.append(el("p", { class: "why", text: "Turn it on to simulate it for this car." }));
  } else {
    const st = R.seats[A.seat] || Object.values(R.seats)[0];
    const fr = R.bands;
    const earMean = st.ears[0].map((v, i) => (v == null || st.ears[1][i] == null ? null : -10 * Math.log10((10 ** (-v / 10) + 10 ** (-st.ears[1][i] / 10)) / 2)));
    const clean = (a) => a && a.map((v) => (v == null ? 0 : v));
    r.append(condPlot([
      { vals: clean(st.bound), freqs: fr, color: "var(--text-secondary)", width: 1.2, dash: "1 3", label: "Coherence bound" },
      { vals: clean(st.wienerMic), freqs: fr, color: "var(--text-secondary)", width: 1.4, dash: "5 3", label: "Non-causal ideal" },
      { vals: clean(st.causalMic), freqs: fr, color: "var(--series-3)", width: 1.6, label: "Best causal" },
      { vals: clean(st.mic), freqs: fr, color: "var(--series-1)", width: 2, label: "At the mic" },
      { vals: clean(earMean), freqs: fr, color: "var(--series-2)", width: 2, label: "At the ears" },
    ], { lo: -6, hi: 20, ticks: [-5, 0, 5, 10, 15, 20], unit: "dB quieter", fLo: 20, fHi: 500, xticks: [31.5, 63, 125, 250] }));
    const t = el("table", { class: "mini" });
    t.append(el("tr", {}, el("th", { text: `${R.band[0]}–${R.band[1]} Hz` }), el("th", { text: "Mic" }), el("th", { text: "Ears L / R" }),
      el("th", { text: "Best causal" })));
    for (const [seat, v] of Object.entries(R.seats)) {
      t.append(el("tr", {}, el("td", { text: SEAT_SHORT[seat] || seat }), el("td", { text: `${v.micDb} dB` }),
        el("td", { text: `${v.earsDb[0]} / ${v.earsDb[1]}` }), el("td", { text: v.causalMicDb == null ? "—" : `${v.causalMicDb} dB` })));
    }
    const ph = R.stabilityPhase;
    r.append(el("div", { class: "table-scroll" }, t), el("p", { class: "why", text:
      `${R.references} accelerometer channels (a triaxial sensor per wheel), ${R.speakers.length} speakers (${R.speakers.join(", ")}), ${R.errorMics} headliner microphones; ` +
      `controller at ${R.fs} Hz with ${R.taps}-tap filters, adapted for ${R.curveDb.length / 2} s (residual ${R.convergedDb} dB at the microphones, all frequencies). ` +
      `Time budget: the vibration reaches the accelerometers ${R.lead.primaryMs} ms ahead of the microphones' noise; the anti-noise needs ${R.lead.secondaryMs} ms ` +
      `(${R.lead.latencyMs} ms of it converters and processing), a ${R.lead.marginMs} ms margin. ` +
      `Above ~250 Hz the ears, 40 cm below the microphones, can get louder: the quiet zone around a microphone shrinks with the wavelength. ` +
      `Stability: with the secondary path measured with only the driver aboard the margin is ${R.stability}; a phase error of 60° keeps it ${ph["60"]}, 95° turns it negative (${ph["95"]}): the 90° rule of filtered-x LMS.` }));
  }
  box.append(r);
}

// ---- personal sound zones ---------------------------------------------------------------------------
function renderZones() {
  const box = clear($("zoneBox"));
  const Z = S.zones;
  if (!Z) return;
  const busy = !!S.busy;
  const front = Z.seats.includes("driver") && Z.seats.includes("passenger");

  // 1. Mode
  const m = el("div", {}, el("h3", { text: "Zone mode" }));
  const ms = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Zone mode" });
  const modes = [{ value: "off", label: "Off" }, { value: "seat", label: "One seat" }];
  if (front) modes.push({ value: "split", label: "Two programmes" }, { value: "volumes", label: "Seat volumes" });
  seg(ms, modes, Z.mode, (v) => { if (v !== Z.mode) send({ action: "zones", mode: v }); });
  ms.querySelectorAll("button").forEach((b) => { if (busy) b.disabled = true; });
  m.append(ms);
  if (Z.mode === "seat") {
    const ss = el("div", { class: "seg small", role: "radiogroup", "aria-label": "Bright seat" });
    seg(ss, Z.seats.map((s) => ({ value: s, label: SEAT_SHORT[s] || s })), Z.seat, (v) => send({ action: "zones", seat: v }));
    m.append(el("p", { class: "why", text: "The seat that hears the music:" }), ss);
  }
  if (Z.mode === "volumes") {
    for (const s of ["driver", "passenger"]) {
      const r = el("input", { type: "range", min: -30, max: 0, step: 1, value: Z.levels[s], "aria-label": `${SEAT_SHORT[s]} level` });
      r.addEventListener("change", () => send({ action: "zones", levels: { [s]: +r.value } }));
      m.append(param(SEAT_SHORT[s], r, el("span", { class: "num", style: "white-space:nowrap", text: `${Z.levels[s]} dB` })));
    }
  }
  const what = {
    off: "Off: the normal tune plays to every seat.",
    seat: `The ${SEAT_SHORT[Z.seat] || Z.seat} hears the programme (summed to mono); every other seat is a dark zone. Listen from another seat to hear how much quieter it is.`,
    split: "The driver hears the programme; the passenger hears a different one (a voice). Each zone's filters keep its sound away from the other seat. Switch the listening seat between driver and passenger.",
    volumes: "The same programme, at its own level for each front seat. Two zones are added together, one per seat.",
  }[Z.mode];
  m.append(el("p", { class: "why", text: what }));
  if (Z.mode !== "off") {
    m.append(el("p", { class: "why", text: Z.playing
      ? `Playing. Subwoofers are silent in zone mode: below ${Z.controlHz[0]} Hz the whole cabin moves as one pressure chamber, so bass reaches every seat whatever the filters do. Zone filters add ${Z.modelDelayMs} ms of latency.`
      : (busy ? "Designing the filters…" : "Filters not designed yet.") }));
  }
  box.append(m);

  // 2. How well it works
  const r = el("div", {}, el("h3", { text: "Acoustic contrast" }));
  r.append(el("button", { type: "button", text: Z.report ? "Measure again" : "Measure the contrast",
    disabled: busy || !Z.ready.includes(Z.seat) ? "" : null, onclick: () => send({ action: "zonesReport" }) }));
  const R = Z.report;
  if (!R) {
    r.append(el("p", { class: "why", text: Z.ready.includes(Z.seat)
      ? "Contrast is the sound energy at the bright seat over the energy at the dark seats, per third octave. Measured at the design microphones and at ears of heads moved the way passengers move."
      : "Turn a zone on first (One seat): its filters are designed then." }));
  } else {
    const fr = R.bands;
    r.append(condPlot([
      { vals: R.tune, freqs: fr, color: "var(--text-secondary)", width: 1.5, dash: "1 3", label: "No zone" },
      { vals: R.ownOnly, freqs: fr, color: "var(--series-2)", width: 1.5, label: "Own speakers" },
      { vals: R.movedOwn, freqs: fr, color: "var(--series-2)", width: 1.2, dash: "4 3" },
      { vals: R.zone, freqs: fr, color: "var(--series-1)", width: 2, label: "Zone filters" },
      { vals: R.movedZone, freqs: fr, color: "var(--series-1)", width: 1.6, dash: "4 3" },
    ], { lo: -10, hi: 40, ticks: [-10, 0, 10, 20, 30, 40], unit: "dB contrast" }));
    const s = R.summary;
    const t = el("table", { class: "mini" });
    t.append(el("tr", {}, el("th", { text: `${s.band[0]}–${s.band[1]} Hz` }), el("th", { text: "Design mics" }), el("th", { text: "Heads moved" })));
    t.append(el("tr", {}, el("td", { text: "Zone filters" }), el("td", { text: `${s.zone} dB` }), el("td", { text: `${s.movedZone} dB (worst ${s.movedWorst})` })));
    t.append(el("tr", {}, el("td", { text: "Own speakers only" }), el("td", { text: `${s.ownOnly} dB` }), el("td", { text: `${s.movedOwn} dB` })));
    t.append(el("tr", {}, el("td", { text: "No zone (the tune)" }), el("td", { text: `${s.tune} dB` }), el("td", { text: "" })));
    r.append(el("div", { class: "table-scroll" }, t), el("p", { class: "why", text:
      `Bright seat: ${SEAT_SHORT[R.seat] || R.seat}; its own speakers: ${R.own.join(", ")}. Dark: ${R.dark.map((d) => SEAT_SHORT[d] || d).join(", ")}. ` +
      `Dashed: mean over heads moved (${R.conditions.join(", ")}). At the bright seat the zone plays the tune's level and balance within ${s.levelErrorDb} dB per third octave (100 Hz–8 kHz). ` +
      `Peak array drive in the controlled band: ${R.effortDb > 0 ? "+" : ""}${R.effortDb} dB vs the tune's own drive for that seat. ` +
      `Below ~${R.controlHz[0]} Hz nothing works (one pressure chamber); above ~${R.controlHz[1] / 1000} kHz the field changes within centimetres, so the filters fade to the seat's own speakers.` }));
  }
  box.append(r);
}

function renderImaging() {
  const box = clear($("imgBox"));
  const I = S.imaging;
  const T = S.imageTest;
  const busy = !!S.busy;

  // 1. Prediction
  const pred = el("div", {}, el("h3", { text: "Where is the voice?" }));
  if (!I) {
    pred.append(el("p", { class: "why", text: "Hidden during the image test, so the prediction cannot steer your answer." }));
  } else {
    pred.append(el("button", { type: "button", text: I.report ? "Locate again" : "Locate the centre image at every seat",
      disabled: busy ? "" : null, onclick: () => send({ action: "imaging" }) }));
    if (I.stale) pred.append(el("p", { class: "why", text: "The tune, preset or head changed since the last prediction: locate again." }));
    const R = I.report;
    if (R && R.available) {
      const legend = el("div", { class: "legend" }, ...R.modes.map((m) => el("span", {},
        el("i", { class: `lg-${MODE_STYLE[m].shape}`, style: `background:${MODE_STYLE[m].color}` }), MODE_STYLE[m].label)),
        el("span", {}, el("i", { class: "lg-tick" }), "Stage centre"), el("span", {}, el("i", { class: "lg-dot" }), "Speakers"));
      pred.append(legend, el("div", { class: "img-dials" }, ...Object.entries(R.seats).map(([seat, row]) => imageDial(seat, row, R.modes))));
      const t = el("table", { class: "mini" });
      t.append(el("tr", {}, el("th", { text: "Seat" }), ...R.modes.map((m) => el("th", { text: MODE_STYLE[m].label.split(" (")[0] })),
        el("th", { text: "Stage centre" })));
      for (const [seat, row] of Object.entries(R.seats)) {
        t.append(el("tr", {}, el("td", { text: SEAT_SHORT[seat] || seat }),
          ...R.modes.map((m) => el("td", { text: fmtAz(row.modes[m].azimuthDeg) })), el("td", { text: fmtAz(row.stageCentreDeg) })));
      }
      pred.append(el("div", { class: "table-scroll" }, t), el("p", { class: "why", text:
        `Preset ${R.preset}, head: ${R.head}. 0° is straight ahead of each listener; the stage centre is the middle of the dash, where sound-quality tuning puts the singer. ` +
        "Predicted with a binaural model: interaural time and level differences of the first 1.5 ms after each speaker's direct sound, checked against published stereo localization data." }));
    } else if (R) {
      pred.append(el("p", { class: "why", text: R.reason }));
    }
  }
  box.append(pred);

  // 2. Centring
  const cen = el("div", {}, el("h3", { text: "Centre the image for one seat" }));
  if (I) {
    const c = I.centring;
    cen.append(el("button", { type: "button", class: "toggle", "aria-pressed": String(c.on), disabled: busy ? "" : null,
      text: c.on ? "Image centring on" : "Centre the image (single-seat presets)", onclick: () => send({ action: "imageCentring", on: !c.on }) }));
    for (const [tune, list] of Object.entries(c.adjustments || {})) {
      for (const a of list) {
        const moves = [];
        if (a.delayMs) moves.push(`${a.delayMs > 0 ? "left" : "right"} group +${Math.abs(a.delayMs)} ms`);
        if (a.levelDb) moves.push(`right group ${a.levelDb > 0 ? "+" : "−"}${Math.abs(a.levelDb)} dB vs left`);
        cen.append(el("p", { class: "cond-fact" }, el("b", { text: `${TUNE_LABEL[tune] || tune}, preset ${a.preset}: ` }),
          moves.length ? `${moves.join(", ")} → image ${fmtAz(a.beforeDeg)} → ${fmtAz(a.afterDeg)}` : `already centred (${fmtAz(a.beforeDeg)})`));
      }
    }
    cen.append(el("p", { class: "why", text: "A tuner's last step: small delay and level offsets between the left and right speakers until the voice sits straight ahead. " +
      "Offsets that put the image next to a jump (where a small head movement would snap it to one door) are refused. " +
      "Presets shared by several seats cannot be fixed this way: what helps the driver hurts the passenger. There the centre speaker and the spatial upmix do the job." }));
  }
  box.append(cen);

  // 3. Listening test
  const lt = el("div", {}, el("h3", { text: "Your ears: where do you hear it?" }));
  if (!T) {
    lt.append(el("button", { type: "button", class: "primary", text: "Start the image test", disabled: busy || (S.blind && !S.blind.done) ? "" : null,
      onclick: () => send({ action: "imageTestStart", repeats: 2 }) }));
    lt.append(el("p", { class: "why", text: `A centred voice plays from your seat (${SEAT_SHORT[S.settings.seat] || S.settings.seat}, preset ${S.settings.preset}) with a hidden mix of tunes and playback modes, each twice. ` +
      "Click where you hear it on the half circle. Your answers are then compared with the prediction. Your head is not the dummy head the prediction uses, so differences are expected and are worth knowing. Headphones without head tracking blur front and back: answer on the front half." }));
  } else if (!T.done) {
    const pct = Math.round((T.answered / T.trials) * 100);
    lt.append(el("div", { class: "progress", role: "progressbar", "aria-valuenow": pct, "aria-valuemin": 0, "aria-valuemax": 100 }, el("i", { style: `width:${pct}%` })),
      el("p", { class: "cond-fact", text: `Trial ${T.trial} of ${T.trials}: where is the voice?` }));
    const W = 300, H = 166, cx = 150, cy = 156, R = 136;
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "img-answer", role: "img", "aria-label": "Answer: click the direction you hear" });
    const [x0, y0] = dialPoint(cx, cy, R, -90), [x1, y1] = dialPoint(cx, cy, R, 90);
    s.append(svg("path", { d: `M${x0},${y0}A${R},${R} 0 0 1 ${x1},${y1}Z`, fill: "var(--surface-2)", stroke: "var(--axis)" }));
    for (const t of [-90, -60, -30, 0, 30, 60, 90]) {
      const [a, b] = dialPoint(cx, cy, R, t), [c, d] = dialPoint(cx, cy, R - 8, t);
      s.append(svg("line", { x1: a, y1: b, x2: c, y2: d, stroke: "var(--axis)" }));
      const [tx, ty] = dialPoint(cx, cy, R - 20, t);
      s.append(svg("text", { x: tx, y: ty + 4, "text-anchor": "middle", fill: "var(--text-secondary)", "font-size": 10, text: t === 0 ? "ahead" : `${Math.abs(t)}${t < 0 ? "L" : "R"}` }));
    }
    s.append(svg("circle", { cx, cy: cy - 2, r: 5, fill: "var(--text-secondary)" }));
    s.addEventListener("click", (ev) => {
      const rc = s.getBoundingClientRect();
      const x = ((ev.clientX - rc.left) / rc.width) * W - cx, y = cy - ((ev.clientY - rc.top) / rc.height) * H;
      const az = Math.max(-90, Math.min(90, (Math.atan2(x, Math.max(y, 0)) * 180) / Math.PI));
      send({ action: "imageAnswer", azimuthDeg: Math.round(az) });
    });
    const typed = el("input", { type: "number", min: -90, max: 90, step: 1, value: 0, style: "width:64px", "aria-label": "Direction in degrees, negative is left" });
    lt.append(s, el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
      el("label", { style: "display:flex;gap:6px;align-items:center" }, "or type degrees (−90 left … +90 right)", typed),
      el("button", { type: "button", text: "Answer", onclick: () => send({ action: "imageAnswer", azimuthDeg: +typed.value || 0 }) }),
      el("button", { type: "button", text: "Stop", onclick: () => send({ action: "imageTestStop" }) })));
  } else {
    const r = T.result;
    const t = el("table", { class: "mini" });
    t.append(el("tr", {}, ...["Tune", "Playback", "You heard", "Predicted", "Difference", "Repeat spread"].map((h) => el("th", { text: h }))));
    for (const c of r.conditions) {
      t.append(el("tr", {}, el("td", { text: TUNE_LABEL[c.tune] || c.tune }), el("td", { text: MODE_STYLE[c.mode].label.split(" (")[0] }),
        el("td", { text: c.heardDeg.map(fmtAz).join(", ") }), el("td", { text: fmtAz(c.predictedDeg) }),
        el("td", { text: `${c.differenceDeg > 0 ? "+" : ""}${c.differenceDeg}°` }), el("td", { text: c.repeatSpreadDeg == null ? "–" : `${c.repeatSpreadDeg}°` })));
    }
    lt.append(el("p", { class: "cond-fact" }, el("b", { text: `Mean difference from the prediction: ${r.meanAbsDifferenceDeg}°` }),
      r.meanRepeatSpreadDeg != null ? ` · your own repeat spread: ${r.meanRepeatSpreadDeg}°` : "",
      r.correlation != null ? ` · correlation ${r.correlation}` : ""),
      el("div", { class: "table-scroll" }, t),
      el("p", { class: "why", text: `Seat ${SEAT_SHORT[T.seat] || T.seat}, preset ${T.preset}. A difference close to your own repeat spread means the model predicts your ears about as well as you can point. ` +
        "A consistent offset in one direction usually comes from your head and ears differing from the dummy head." }),
      el("button", { type: "button", text: "Close the result", onclick: () => send({ action: "imageTestStop" }) }));
  }
  box.append(lt);
}
