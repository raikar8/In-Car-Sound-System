// Car audio from first principles: shared helpers for the lecture labs.
// Plotting (SVG), small complex arithmetic, RBJ biquads, an FFT, and sound playback.
window.C = (() => {
  const NS = "http://www.w3.org/2000/svg";
  const col = { teal: "#4fc1c6", yellow: "#f7e463", red: "#e8452c", blue: "#7f8cff", ink: "#e9edf9",
    dim: "#a3aed3", grid: "rgba(233,237,249,.10)", axis: "rgba(233,237,249,.35)" };
  const $ = (s, r = document) => r.querySelector(s);
  const val = id => +document.getElementById(id).value;

  function el(tag, attrs = {}, parent) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null) continue;
      if (k === "text") e.textContent = v; else e.setAttribute(k, v);
    }
    if (parent) parent.appendChild(e);
    return e;
  }

  const linspace = (a, b, n) => Array.from({ length: n }, (_, i) => a + (b - a) * i / (n - 1));
  const logspace = (a, b, n) => Array.from({ length: n }, (_, i) => a * (b / a) ** (i / (n - 1)));
  const db = x => 20 * Math.log10(Math.max(Math.abs(x), 1e-12));
  const dbp = p => 10 * Math.log10(Math.max(p, 1e-24));
  const fmtHz = f => f >= 1000 ? `${+(f / 1000).toFixed(f % 1000 ? 1 : 0)}k` : `${+f.toFixed(f < 10 ? 1 : 0)}`;
  const fmt = (x, d = 1) => (Math.abs(x) < 1e-9 ? 0 : x).toFixed(d);

  function niceTicks(a, b, n = 5) {
    const span = b - a;
    let step = 10 ** Math.floor(Math.log10(span / n));
    for (const m of [1, 2, 2.5, 5, 10]) { if (span / (step * m) <= n) { step *= m; break; } }
    const out = [];
    for (let v = Math.ceil(a / step) * step; v <= b + step * 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }

  // plot(svg, series, opts): series = [{x, y, color, width, dash, label, type: "line"|"stem"|"dots"|"area"}]
  // opts: xmin xmax ymin ymax xlog xticks yticks xfmt yfmt xlabel ylabel h legend(false) marks([{x, label}])
  function plot(svg, series, o = {}) {
    const W = Math.max(svg.clientWidth || svg.parentNode.clientWidth || 600, 260);
    const H = o.h || Math.round(Math.min(380, Math.max(220, W * 0.52)));
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.style.height = `${H}px`;
    svg.replaceChildren();
    const L = o.left ?? 48, R = o.right ?? 12, B = o.bottom ?? 36;
    // legend first: it wraps onto as many rows as the width needs
    const items = [];
    let lx = L, row = 0;
    if (o.legend !== false) {
      for (const s of series) {
        if (!s.label) continue;
        const w = 26 + s.label.length * 7;
        if (lx + w > W - R && lx > L) { row += 1; lx = L; }
        items.push({ s, x: lx, y: 10 + 16 * row });
        lx += w;
      }
    }
    const T = (o.top ?? 10) + (items.length ? 16 * (row + 1) : 0) + (o.ylabel && items.length ? 18 : 0);
    const { xmin, xmax, ymin, ymax } = o;
    const xs = o.xlog ? v => L + Math.log(v / xmin) / Math.log(xmax / xmin) * (W - L - R)
                      : v => L + (v - xmin) / (xmax - xmin) * (W - L - R);
    const ys = v => T + (1 - (v - ymin) / (ymax - ymin)) * (H - T - B);
    const xt = o.xticks || (o.xlog ? [2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000].filter(v => v >= xmin && v <= xmax)
                                   : niceTicks(xmin, xmax, Math.max(3, Math.floor((W - L) / 80))));
    const yt = o.yticks || niceTicks(ymin, ymax, Math.max(3, Math.floor((H - T - B) / 45)));
    const xf = o.xfmt || (o.xlog ? fmtHz : v => `${+v.toFixed(6)}`);
    const yf = o.yfmt || (v => `${+v.toFixed(6)}`);
    for (const v of yt) {
      el("line", { x1: L, x2: W - R, y1: ys(v), y2: ys(v), stroke: v === 0 && ymin < 0 ? col.axis : col.grid }, svg);
      el("text", { x: L - 6, y: ys(v) + 4, "text-anchor": "end", fill: col.dim, "font-size": 12, text: yf(v) }, svg);
    }
    for (const v of xt) {
      el("line", { x1: xs(v), x2: xs(v), y1: T, y2: H - B, stroke: col.grid }, svg);
      el("text", { x: xs(v), y: H - B + 16, "text-anchor": "middle", fill: col.dim, "font-size": 12, text: xf(v) }, svg);
    }
    if (o.xlabel) el("text", { x: W - R, y: H - 4, "text-anchor": "end", fill: col.dim, "font-size": 12, text: o.xlabel }, svg);
    if (o.ylabel) el("text", { x: 4, y: T - 10 > 10 ? T - 10 : 12, fill: col.dim, "font-size": 12, text: o.ylabel }, svg);
    const id = `c${Math.random().toString(36).slice(2, 8)}`;
    const cp = el("clipPath", { id }, el("defs", {}, svg));
    el("rect", { x: L, y: T - 2, width: W - L - R, height: H - T - B + 4 }, cp);
    const g = el("g", { "clip-path": `url(#${id})` }, svg);
    const cy = v => Math.max(-1e4, Math.min(1e4, ys(v)));
    for (const s of series) {
      const c = s.color || col.teal;
      if (s.type === "stem") {
        s.x.forEach((x, i) => {
          if (!isFinite(s.y[i])) return;
          el("line", { x1: xs(x), x2: xs(x), y1: cy(Math.max(ymin, Math.min(0, ymax))), y2: cy(s.y[i]), stroke: c, "stroke-width": s.width || 2 }, g);
          el("circle", { cx: xs(x), cy: cy(s.y[i]), r: s.r || 3.5, fill: c }, g);
        });
        continue;
      }
      if (s.type === "dots") {
        s.x.forEach((x, i) => isFinite(s.y[i]) && el("circle", { cx: xs(x), cy: cy(s.y[i]), r: s.r || 4, fill: c }, g));
        continue;
      }
      let d = "", pen = false;
      s.x.forEach((x, i) => {
        const y = s.y[i];
        if (!isFinite(y) || (o.xlog && x <= 0)) { pen = false; return; }
        d += `${pen ? "L" : "M"}${xs(x).toFixed(1)},${cy(y).toFixed(1)}`;
        pen = true;
      });
      if (s.type === "area" && d) {
        const base = ys(Math.max(ymin, Math.min(0, ymax)));
        el("path", { d: `${d}L${xs(s.x[s.x.length - 1]).toFixed(1)},${base}L${xs(s.x[0]).toFixed(1)},${base}Z`, fill: c, opacity: s.opacity ?? 0.25 }, g);
      }
      el("path", { d, fill: "none", stroke: c, "stroke-width": s.width || 2, "stroke-dasharray": s.dash || null, "stroke-linejoin": "round", "stroke-linecap": "round" }, g);
    }
    for (const m of o.marks || []) {
      el("line", { x1: xs(m.x), x2: xs(m.x), y1: T, y2: H - B, stroke: m.color || col.yellow, "stroke-dasharray": "4 4" }, svg);
      if (m.label) el("text", { x: xs(m.x) + 4, y: T + 14, fill: m.color || col.yellow, "font-size": 12, text: m.label }, svg);
    }
    for (const it of items) {
      el("line", { x1: it.x, x2: it.x + 16, y1: it.y, y2: it.y, stroke: it.s.color || col.teal, "stroke-width": 2.5, "stroke-dasharray": it.s.dash || null }, svg);
      el("text", { x: it.x + 20, y: it.y + 4, fill: col.ink, "font-size": 12, text: it.s.label }, svg);
    }
    return { xs, ys, W, H, L, R, T, B, g };
  }

  // lab(root, draw): wire every input inside root to draw(); show values in <output for=id>; redraw on resize.
  function lab(root, draw) {
    if (typeof root === "string") root = document.getElementById(root);
    const run = () => {
      for (const i of root.querySelectorAll("input,select")) {
        const o = root.querySelector(`output[for="${i.id}"]`);
        if (o && i.type !== "checkbox") o.textContent = i.dataset.unit != null ? `${i.value}${i.dataset.unit}` : i.value;
      }
      try { draw(); } catch (e) { console.error(e); }
    };
    root.addEventListener("input", run);
    root.addEventListener("change", run);
    let w = 0;
    const ro = new ResizeObserver(() => { if (root.clientWidth !== w) { w = root.clientWidth; run(); } });
    ro.observe(root);
    run();
    return run;
  }

  // complex numbers as [re, im]
  const cx = {
    add: (a, b) => [a[0] + b[0], a[1] + b[1]],
    sub: (a, b) => [a[0] - b[0], a[1] - b[1]],
    mul: (a, b) => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]],
    div: (a, b) => { const d = b[0] * b[0] + b[1] * b[1]; return [(a[0] * b[0] + a[1] * b[1]) / d, (a[1] * b[0] - a[0] * b[1]) / d]; },
    abs: a => Math.hypot(a[0], a[1]),
    arg: a => Math.atan2(a[1], a[0]),
    exp: th => [Math.cos(th), Math.sin(th)],
    scale: (a, k) => [a[0] * k, a[1] * k],
  };

  // H(e^{jw}) of b/a at frequency f
  function freqz(b, a, f, fs) {
    const w = 2 * Math.PI * f / fs;
    let num = [0, 0], den = [0, 0];
    b.forEach((c, k) => { num = cx.add(num, cx.scale(cx.exp(-w * k), c)); });
    a.forEach((c, k) => { den = cx.add(den, cx.scale(cx.exp(-w * k), c)); });
    return cx.div(num, den);
  }

  // RBJ cookbook biquads, normalized a0 = 1
  function rbj(type, f0, fs, Q, gainDb = 0) {
    const A = 10 ** (gainDb / 40), w = 2 * Math.PI * f0 / fs, cw = Math.cos(w), sw = Math.sin(w), al = sw / (2 * Q);
    let b, a;
    switch (type) {
      case "lowpass": b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]; a = [1 + al, -2 * cw, 1 - al]; break;
      case "highpass": b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]; a = [1 + al, -2 * cw, 1 - al]; break;
      case "bandpass": b = [al, 0, -al]; a = [1 + al, -2 * cw, 1 - al]; break;
      case "notch": b = [1, -2 * cw, 1]; a = [1 + al, -2 * cw, 1 - al]; break;
      case "allpass": b = [1 - al, -2 * cw, 1 + al]; a = [1 + al, -2 * cw, 1 - al]; break;
      case "peaking": b = [1 + al * A, -2 * cw, 1 - al * A]; a = [1 + al / A, -2 * cw, 1 - al / A]; break;
      case "lowshelf": { const s = 2 * Math.sqrt(A) * al;
        b = [A * ((A + 1) - (A - 1) * cw + s), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - s)];
        a = [(A + 1) + (A - 1) * cw + s, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - s]; break; }
      case "highshelf": { const s = 2 * Math.sqrt(A) * al;
        b = [A * ((A + 1) + (A - 1) * cw + s), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - s)];
        a = [(A + 1) - (A - 1) * cw + s, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - s]; break; }
      default: throw new Error(type);
    }
    return { b: b.map(x => x / a[0]), a: a.map(x => x / a[0]) };
  }

  // run a biquad over a signal (direct form I)
  function filter(bq, x) {
    const { b, a } = bq, y = new Float64Array(x.length);
    let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
    for (let n = 0; n < x.length; n++) {
      const v = b[0] * x[n] + b[1] * x1 + b[2] * x2 - a[1] * y1 - a[2] * y2;
      x2 = x1; x1 = x[n]; y2 = y1; y1 = v; y[n] = v;
    }
    return y;
  }

  // in-place radix-2 FFT on Float64Array re/im (length a power of 2)
  function fft(re, im) {
    const n = re.length;
    for (let i = 1, j = 0; i < n; i++) {
      let bit = n >> 1;
      for (; j & bit; bit >>= 1) j ^= bit;
      j ^= bit;
      if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; }
    }
    for (let len = 2; len <= n; len <<= 1) {
      const ang = -2 * Math.PI / len, wr = Math.cos(ang), wi = Math.sin(ang);
      for (let i = 0; i < n; i += len) {
        let cr = 1, ci = 0;
        for (let k = 0; k < len / 2; k++) {
          const ar = re[i + k + len / 2] * cr - im[i + k + len / 2] * ci;
          const ai = re[i + k + len / 2] * ci + im[i + k + len / 2] * cr;
          re[i + k + len / 2] = re[i + k] - ar; im[i + k + len / 2] = im[i + k] - ai;
          re[i + k] += ar; im[i + k] += ai;
          const t = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = t;
        }
      }
    }
  }

  // deterministic noise so labs look the same every time
  function rng(seed = 1) {
    let s = seed >>> 0;
    return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  }
  function gauss(r) { const u = Math.max(r(), 1e-12), v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }

  // play a mono or stereo buffer (call from a click handler)
  let ctx = null, current = null;
  function play(chans, fs, gain = 0.25) {
    try {
      ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
      if (ctx.state === "suspended") ctx.resume();
      stop();
      const ch = Array.isArray(chans) ? chans : [chans];
      const buf = ctx.createBuffer(ch.length, ch[0].length, fs);
      ch.forEach((c, i) => buf.copyToChannel(Float32Array.from(c), i));
      const src = ctx.createBufferSource(), g = ctx.createGain();
      g.gain.value = gain;
      src.buffer = buf; src.connect(g).connect(ctx.destination); src.start();
      current = src;
      return src;
    } catch (e) { console.error(e); return null; }
  }
  function stop() { try { if (current) current.stop(); } catch (e) { /* already stopped */ } current = null; }

  return { col, $, val, el, linspace, logspace, db, dbp, fmtHz, fmt, niceTicks, plot, lab, cx, freqz, rbj, filter, fft, rng, gauss, play, stop };
})();

// Typeset the maths once KaTeX has loaded (the page reads fine as plain TeX if it never does).
window.addEventListener("load", () => {
  try {
    if (window.renderMathInElement) {
      renderMathInElement(document.body, { delimiters: [{ left: "\\[", right: "\\]", display: true }, { left: "\\(", right: "\\)", display: false }], throwOnError: false });
    }
  } catch (e) { console.error(e); }
});
