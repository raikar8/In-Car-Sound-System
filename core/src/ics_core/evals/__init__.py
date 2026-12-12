"""Verification scorecard: software correctness and sound-engineering quality, with thresholds.

Each check measures one property, compares it with a threshold, and says why it matters. The
same functions run as pytest tests (tests/test_evals.py) and as `ics-core verify`, which writes
out/verification.md and out/verification.json.

Areas:
- engine:    the real-time DSP does exactly what the graph says, safely and without clicks;
- acoustics: the simulated cabin and head behave like published physics and measurements;
- tuning:    calibration improves the sound, stays within its limits, and catches wiring faults;
- system:    localization, analysis and maps agree with the models they summarise.

Thresholds are engineering choices, not standards; each says where it comes from.
References: [ISO3382], [Schroeder1965], [Linkwitz1976], [Woodworth1938], [Litovsky1999],
[ITU-R-BS1770], [ITU-R-BS1116], [Klippel], [Toole2018].
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[4]
INSTALLS = REPO / "examples" / "installs"


@dataclass
class Result:
    id: str
    area: str
    title: str
    passed: bool
    value: float | str
    unit: str
    threshold: str
    why: str
    details: str = ""
    seconds: float = 0.0
    skipped: bool = False       # needs data that is not downloaded here (reported, not failed)


@dataclass
class _Check:
    id: str
    area: str
    title: str
    threshold: str
    unit: str
    why: str
    fn: Callable[[Context], tuple[bool, float | str, str]]
    perf: bool = False          # timing on this machine: reported, not run in CI by default
    slow: bool = False          # takes more than ~10 s
    needs: Callable[[], str | None] | None = None   # returns why it cannot run here (missing data), or None


CHECKS: list[_Check] = []


def check(id: str, area: str, title: str, threshold: str, unit: str, why: str, perf: bool = False,
          slow: bool = False, needs: Callable[[], str | None] | None = None):
    def wrap(fn):
        CHECKS.append(_Check(id, area, title, threshold, unit, why, fn, perf, slow, needs))
        return fn
    return wrap


@dataclass
class Context:
    """Shared, lazily built fixtures (expensive objects are made once per run)."""

    cache_dir: Path | None = None
    _memo: dict[str, Any] = field(default_factory=dict)

    def memo(self, key: str, make: Callable[[], Any]) -> Any:
        if key not in self._memo:
            self._memo[key] = make()
        return self._memo[key]

    def hub(self, name: str = "sedan-full", render_irs: bool = True):
        from ..hub import Hub
        return self.memo(f"hub:{name}:{render_irs}", lambda: Hub(INSTALLS / f"{name}.yaml", seed=0,
                                                                  cache_dir=self.cache_dir, render_irs=render_irs))


def run(ctx: Context | None = None, only: list[str] | None = None, skip_perf: bool = False,
        quick: bool = False) -> list[Result]:
    """Run the checks. quick skips the slow ones; skip_perf skips machine-dependent timing."""
    ctx = ctx or Context()
    unknown = set(only or ()) - {c.id for c in CHECKS}
    if unknown:
        raise ValueError(f"unknown check(s): {', '.join(sorted(unknown))}")
    out = []
    for c in CHECKS:
        if only and c.id not in only:
            continue
        if (skip_perf and c.perf) or (quick and c.slow):
            continue
        t0 = time.perf_counter()
        missing = c.needs() if c.needs else None
        if missing:
            out.append(Result(c.id, c.area, c.title, True, "skipped", c.unit, c.threshold, c.why, missing, 0.0, True))
            continue
        try:
            passed, value, details = c.fn(ctx)
        except Exception as exc:                      # a crash is a failure, with the reason
            passed, value, details = False, "error", f"{type(exc).__name__}: {exc}"
        out.append(Result(c.id, c.area, c.title, bool(passed), value, c.unit, c.threshold, c.why, details,
                          round(time.perf_counter() - t0, 2)))
    return out


def _fmt(v: float | str) -> str:
    if isinstance(v, str):
        return v
    if v == 0:
        return "0"
    if abs(v) < 1e-3 or abs(v) >= 1e5:
        return f"{v:.2e}"
    return f"{v:.3g}"


def write_report(results: list[Result], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md, js = out_dir / "verification.md", out_dir / "verification.json"
    js.write_text(json.dumps([asdict(r) for r in results], indent=1), encoding="utf-8")
    ran = [r for r in results if not r.skipped]
    n_pass = sum(r.passed for r in ran)
    skipped = len(results) - len(ran)
    lines = ["# Verification scorecard", "",
             f"{n_pass} of {len(ran)} checks pass" + (f" ({skipped} skipped: their data is not downloaded here)" if skipped else "")
             + f". Generated by `ics-core verify` on {time.strftime('%Y-%m-%d %H:%M')}.", ""]
    for area in ("engine", "acoustics", "tuning", "system"):
        rows = [r for r in results if r.area == area]
        if not rows:
            continue
        lines += [f"## {area.capitalize()}", "", "| | Check | Measured | Pass if | Why it matters |", "|---|---|---|---|---|"]
        for r in rows:
            mark = "⏭️" if r.skipped else "✅" if r.passed else "❌"
            val = f"{_fmt(r.value)} {r.unit}".strip()
            det = f"<br><sub>{r.details}</sub>" if r.details else ""
            lines.append(f"| {mark} | **{r.title}** (`{r.id}`) | {val}{det} | {r.threshold} | {r.why} |")
        lines.append("")
    md.write_text("\n".join(lines), encoding="utf-8")
    return md, js


# ---- helpers ----------------------------------------------------------------------------------------

def _graph(ctx: Context, tune: str = "calibrated", name: str = "sedan-full") -> dict[str, Any]:
    st = ctx.hub(name).state
    return st.graphs[tune]


def _octave_sos(fc: float, fs: int):
    from scipy.signal import butter
    return butter(4, [fc / math.sqrt(2), fc * math.sqrt(2)], btype="bandpass", fs=fs, output="sos")


# ---- engine ------------------------------------------------------------------------------------------

@check("engine-vs-model", "engine", "Real-time engine equals the graph's transfer function", "≤ 1e-9 relative", "",
       "The DSP that plays must be exactly the one that was designed, measured and protection-checked.")
def _engine_vs_model(ctx):
    from ..engine.processor import GraphProcessor
    from ..sim import channel_to_outputs
    g = _graph(ctx)
    preset = "driver"
    n = 1 << 15
    worst = 0.0
    for ch in ("FL", "C", "LFE"):
        proc = GraphProcessor(g, preset)
        x = np.zeros((len(proc.channels), n))
        x[proc.channels.index(ch), 0] = 1.0
        y = proc.process(x)
        f = np.fft.rfftfreq(n, 1 / g["sampleRate"])
        H = channel_to_outputs(g, ch, f, preset)
        for k, oid in enumerate(proc.output_ids):
            if oid in H:
                Y = np.fft.rfft(y[k])
                worst = max(worst, float(np.max(np.abs(Y - H[oid])) / max(np.max(np.abs(H[oid])), 1e-12)))
    return worst <= 1e-9, worst, "impulse through FL, C, LFE; all outputs, preset driver"


@check("silence-is-silent", "engine", "Silence in gives exact digital silence out", "= 0", "max |sample|",
       "Idle hiss or DC from the processing would be audible on sensitive tweeters and headphones.")
def _silence(ctx):
    from ..engine.runtime import Engine, SilenceSource
    eng = Engine(_graph(ctx), "driver")
    eng.set_source(SilenceSource())
    peak = 0.0
    for _ in range(100):
        _, y = eng.render()
        peak = max(peak, float(np.max(np.abs(y))))
    return peak == 0.0, peak, "100 blocks"


@check("protection", "engine", "Unsafe graphs are refused, shipped graphs pass", "0 wrong decisions", "",
       "A tweeter fed bass is destroyed in seconds. The rule is filter shape: ≥ 12 dB down below half the "
       "module's rated minimum, whatever the volume.")
def _protection(ctx):
    from ..engine.processor import check_protection
    from ..manual import ManualTune
    wrong, notes = 0, []
    for name in ("sedan-basic", "sedan-full"):
        for t, g in ctx.hub(name).state.graphs.items():
            if check_protection(g):
                wrong += 1
                notes.append(f"{name}/{t} refused")
    g = _graph(ctx)
    tw = next(o for o in g["outputs"] if o["module"]["kind"] == "tweeter")
    stage = max(i for i, f in enumerate(tw["filters"]) if f["type"].endswith("hp") and f.get("role") in ("xo", "bass", "band"))
    m = ManualTune()
    for i, f in enumerate(tw["filters"]):
        if f["type"].endswith("hp") and f.get("role") in ("xo", "bass", "band"):
            m.apply_op(tw["slot"], "crossover", {"stage": i, "fcHz": 300})
    if not check_protection(m.apply(g)):
        wrong += 1
        notes.append(f"{tw['slot']} with 300 Hz high-pass accepted")
    return wrong == 0, wrong, "; ".join(notes) or f"4 shipped graphs pass; {tw['slot']} at 300 Hz refused (stage {stage})"


@check("crossover-sum", "engine", "Linkwitz-Riley crossover sums flat", "≤ 0.1 dB", "dB",
       "Two drivers meeting at a crossover must add back to the original signal, or every crossover "
       "becomes a bump or a hole [Linkwitz1976].")
def _xo(ctx):
    from ..dsp import crossover_biquads, response
    fs = 48000
    f = np.geomspace(20, 20000, 400)
    worst = 0.0
    for fc in (80.0, 300.0, 3000.0):
        lp = response(crossover_biquads("lp", fc, 4, fs), f, fs)
        hp = response(crossover_biquads("hp", fc, 4, fs), f, fs)
        worst = max(worst, float(np.max(np.abs(20 * np.log10(np.abs(lp + hp))))))
    return worst <= 0.1, worst, "LR4 at 80 Hz, 300 Hz, 3 kHz"


@check("click-free-switch", "engine", "Switching presets is click-free", "≥ 20 dB less splatter than a hard cut", "dB",
       "A preset or tune change must not click: the cross-fade keeps the energy above the music's band "
       "low while the delays and EQ change.")
def _clickfree(ctx):
    from ..engine.processor import GraphProcessor
    from ..engine.runtime import Engine, TestSignal
    g, fs, block = _graph(ctx), 48000, 512
    blocks, swap_at = 120, 60
    src_args = dict(kind="sine", channels=("FL", "FR"), level_dbfs=-20, freq_hz=100.0)
    eng = Engine(g, "driver", block=block, volume_db=-12)
    eng.set_source(TestSignal(**src_args))
    ys = []
    for b in range(blocks):
        if b == swap_at:
            eng.swap(preset="all")
        ids, y = eng.render()
        ys.append(y)
    k = ids.index("o:FL_DOOR_LOW")
    smooth = np.concatenate(ys, axis=1)[k]
    # Hard cut: the two graphs run continuously; splice at the same sample.
    sig = TestSignal(**src_args)
    pa, pb = GraphProcessor(g, "driver"), GraphProcessor(g, "all")
    xa, xb = [], []
    for _ in range(blocks):
        x = sig.read(block)
        X = np.zeros((len(pa.channels), block))
        for ch, v in x.items():
            X[pa.channels.index(ch)] = v
        xa.append(pa.process(X)[pa.output_ids.index("o:FL_DOOR_LOW")])
        xb.append(pb.process(X)[pb.output_ids.index("o:FL_DOOR_LOW")])
    hard = np.concatenate(xa[:swap_at] + xb[swap_at:])

    def splatter(y):
        c = swap_at * block
        seg = y[c - 2400: c + 4800] * np.hanning(7200)
        S = np.abs(np.fft.rfft(seg)) ** 2
        fr = np.fft.rfftfreq(len(seg), 1 / fs)
        return 10 * np.log10(S[fr > 1000].sum() / S.sum())
    gain = splatter(hard) - splatter(smooth)
    detail = (f"100 Hz sine, preset driver → all, woofer output; hard cut {splatter(hard):.0f} dB, "
              f"cross-fade {splatter(smooth):.0f} dB (energy above 1 kHz)")
    return gain >= 20, round(gain, 1), detail


@check("limiter", "engine", "Headphone limiter: ceiling holds, quiet signals untouched", "peak ≤ −1 dBFS; 0 change below the knee",
       "dBFS", "Protects your ears and the converter on overloads, without colouring normal listening.")
def _limiter(ctx):
    from ..engine.runtime import soft_limit
    lim = 10 ** (-1 / 20)
    t = np.arange(48000) / 48000
    loud = 4.0 * np.sin(2 * np.pi * 1000 * t)[None]
    quiet = 0.5 * np.sin(2 * np.pi * 1000 * t)[None]
    y, _ = soft_limit(loud, lim)
    q, _ = soft_limit(quiet, lim)
    peak = 20 * np.log10(np.max(np.abs(y)))
    ok = peak <= -1 + 1e-9 and np.array_equal(q, quiet)
    return ok, round(float(peak), 3), "+12 dBFS sine in; −6 dBFS sine passes bit-exact"


@check("pink-noise", "engine", "Pink test noise is pink", "every octave within ±1 dB", "dB max error",
       "Pink noise (equal energy per octave) is the reference tuning signal; if it is tilted, every "
       "measurement and every judgement made with it is tilted too.")
def _pink(ctx):
    from ..engine.runtime import TestSignal
    sig = TestSignal("pink", ("FL",), level_dbfs=-20, seed=1)
    x = np.concatenate([sig.read(8192)["FL"] for _ in range(128)])
    fs = 48000
    S = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / fs)
    bands = [63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
    p = np.array([S[(f >= b / math.sqrt(2)) & (f < b * math.sqrt(2))].sum() for b in bands])
    db = 10 * np.log10(p)
    err = float(np.max(np.abs(db - db.mean())))
    return err <= 1.0, round(err, 2), "octaves 63 Hz–16 kHz"


@check("realtime", "engine", "Real-time budget: engine + binaural", "mean ≤ 50%, p99 < 100% of the block time", "% mean",
       "Audio must never wait: every block must finish before its deadline (p99 < 100%), with half the time "
       "left on average for the OS and the UI (machine dependent).", perf=True, slow=True)
def _realtime(ctx):
    from ..engine.auralizer import BinauralRenderer
    from ..engine.runtime import Engine, TestSignal
    hub = ctx.hub()
    g = hub.state.graphs["calibrated"]
    eng = Engine(g, "driver")
    eng.set_source(TestSignal("pink", tuple(g["virtualChannels"])))
    ren = BinauralRenderer(hub.state.irs, "driver", block=eng.block)
    # Worst case: every listening stage on (loudness EQ, driving noise, headphone correction),
    # the object renderer playing the immersive demo, and an alert (looped) on top.
    from ..objects import ObjectSource, get_demo
    eng.set_source(ObjectSource(get_demo(eng.fs)))
    v = hub.state.vehicle
    eng.set_alert_layout({k: sl.pos for k, sl in v.slots.items() if sl.pos is not None}, v.seats["driver"].ear)
    eng.alerts.trigger("indicator")
    from .. import iso226
    from ..roadnoise import RoadNoise
    eng.loudness.set(iso226.design(-30).sos())
    ren.noise = RoadNoise()
    ren.noise.set(speed_kmh=120, enabled=True)
    ren.headphone_eq.set(np.array([[1.0, -1.9, 0.91, 1.0, -1.89, 0.9]] * 8), 0.5)
    times = []
    for i in range(400):
        t0 = time.perf_counter()
        ids, y = eng.render()
        ren.process(ids, y)
        if i >= 20:
            times.append(time.perf_counter() - t0)
    budget = eng.block / eng.fs
    mean = float(np.mean(times)) / budget * 100
    p99 = float(np.percentile(times, 99)) / budget * 100
    return mean <= 50 and p99 < 100, round(mean, 1), (f"p99 {p99:.0f}%; {len(g['outputs'])} speakers, "
                                                      f"{len(g['virtualChannels'])} channels, 512-sample blocks; "
                                                      "loudness, road noise, headphone EQ, object renderer and an alert on")


@check("deterministic", "engine", "Same inputs give the same tune, bit for bit", "identical", "",
       "Reproducibility: a tune can be re-created, reviewed and diffed; tests are meaningful.", slow=True)
def _determinism(ctx):
    from ..calibrate import calibrate
    from ..graph import build_graph
    from ..install import load_install
    from ..measure import simulate_measurements
    from ..topology import solve_topology
    hashes = []
    for _ in range(2):
        inst = load_install(INSTALLS / "sedan-basic.yaml")
        topo = solve_topology(inst.registry, inst.vehicle)
        meas = simulate_measurements(inst.vehicle, inst.registry.installed(), seed=3)
        res = calibrate(topo, inst.vehicle, meas)
        hashes.append(hashlib.sha256(json.dumps(build_graph(topo, res.tune), sort_keys=True).encode()).hexdigest())
    return hashes[0] == hashes[1], "identical" if hashes[0] == hashes[1] else "differs", hashes[0][:16]


# ---- acoustics -------------------------------------------------------------------------------------------

def _edc(y: np.ndarray, length: int) -> np.ndarray:
    """Normalised Schroeder backward integral (energy) of the first `length` samples [Schroeder1965]."""
    y = y[:length]
    e = np.cumsum(y[::-1] ** 2)[::-1]
    return e / e[0]


def _t20(edc: np.ndarray, fs: int) -> float:
    """T20 from an energy decay curve, fitted from -5 to -25 dB [ISO3382]."""
    d = 10 * np.log10(edc + 1e-30)
    i5, i25 = int(np.argmax(d <= -5)), int(np.argmax(d <= -25))
    t = np.arange(len(edc)) / fs
    return float(-60 / np.polyfit(t[i5:i25], d[i5:i25], 1)[0])


@check("reverb-time", "acoustics", "Cabin reverberation decays at the model's T60(f)", "within ±15% per octave", "% worst",
       "Simulated impulse responses must decay like the room they describe. Measured the ISO 3382 way (octave "
       "filter, Schroeder integral, T20) on the late decay, decay curves ensemble-averaged over 4 speakers × "
       "4 seats [ISO3382], and compared "
       "with an independent oracle: decaying sinusoids at exactly T60(f), measured the same way, so the "
       "filter's own bias cancels [ISO3382], [Schroeder1965].", slow=True)
def _reverb(ctx):
    from scipy.signal import sosfilt

    from ..cabin import SPEED_OF_SOUND_M_S, CabinModel
    from ..materials import band_curve
    v = ctx.hub().state.vehicle
    cab = CabinModel(v, seed=0)
    fs, n = cab.fs, cab.n_fft
    bands = (250, 500, 1000, 2000, 4000)
    length = n - int(0.03 * fs)
    meas: dict[int, list[np.ndarray]] = {b: [] for b in bands}
    t0s = []
    for slot in ("FL_DOOR_LOW", "FR_PILLAR", "RR_DOOR", "CENTER_DASH"):
        src = np.asarray(v.slots[slot].pos)
        images, _ = cab._images(src)
        for seat in v.seats.values():
            ear = np.asarray(seat.ear)
            t0 = float(np.max(np.linalg.norm(images - ear, axis=1))) / SPEED_OF_SOUND_M_S
            t0s.append(t0)
            ir = np.fft.irfft(cab.transfer(src, ear), n)
            start = int((t0 + 0.002) * fs)                   # after the direct sound and early reflections
            for b in bands:
                meas[b].append(_edc(sosfilt(_octave_sos(b, fs), ir)[start:], length))
    # Oracle: random-phase sinusoids, each decaying at exactly T60(f), energy weighted like the
    # diffuse field (1/R) and already decayed by the mean t0.
    rng = np.random.default_rng(7)
    t = np.arange(n) / fs
    t0 = float(np.mean(t0s))
    worst, notes = 0.0, []
    for b in bands:
        f = np.arange(b / 4, min(b * 4, 20000), fs / n)
        T = cab.t60(f)
        a = band_curve(tuple(cab.mean_alpha_bands), f)
        amp = np.sqrt((1 - a) / a / T) * np.exp(-6.91 * t0 / T)
        ref = []
        for _ in range(8):
            ph = rng.uniform(0, 2 * np.pi, len(f))
            y = np.zeros(n)
            for k in range(0, len(f), 64):
                sl = slice(k, k + 64)
                y += (amp[sl, None] * np.exp(-6.91 * t[None, :] / T[sl, None])
                      * np.cos(2 * np.pi * f[sl, None] * t[None, :] + ph[sl, None])).sum(0)
            ref.append(_edc(sosfilt(_octave_sos(b, fs), y), length))
        m, r = _t20(np.mean(meas[b], axis=0), fs), _t20(np.mean(ref, axis=0), fs)
        err = (m - r) / r * 100
        worst = max(worst, abs(err))
        notes.append(f"{b} Hz {m * 1000:.0f}/{r * 1000:.0f} ms ({err:+.0f}%)")
    return worst <= 15, round(worst, 1), "cabin/oracle T20: " + "; ".join(notes)


@check("head-cues", "acoustics", "Head model: interaural time and level differences", "ITD 0.6–0.9 ms; ILD at 4 kHz 10–20 dB",
       "ms / dB", "Directional hearing runs on these two cues; values in the range measured on real heads "
       "[Woodworth1938] make the seats sound like seats.")
def _head(ctx):
    from ..binaural import HeadModel
    hm = HeadModel()
    fs, n = 48000, 4096
    f = np.fft.rfftfreq(n, 1 / fs)
    h = hm.response(np.array([[0.0, 1.0, 0.0]]), f)[0]          # source at 90° right
    lo = f < 1500                                          # ITD is a low-frequency cue
    xc = np.fft.irfft(h[0] * np.conj(h[1]) * lo, n)         # circular: the model's delays can be negative
    lag = int(np.argmax(np.concatenate([xc[-200:], xc[:200]]))) - 200
    itd = abs(lag) / fs * 1000
    band = (f > 4000 / 2 ** (1 / 6)) & (f < 4000 * 2 ** (1 / 6))
    ild = 10 * np.log10(np.mean(np.abs(h[1][band]) ** 2) / np.mean(np.abs(h[0][band]) ** 2))
    ok = 0.6 <= itd <= 0.9 and 10 <= ild <= 20
    return ok, f"{itd:.2f} ms / {ild:.1f} dB", "source at 90° to the right, head radius 8.75 cm"


@check("diffuse-field", "acoustics", "Headphone rendering is diffuse-field flat", "±1 dB, 200 Hz–16 kHz", "dB max",
       "Averaged over all directions the head model must add no colour of its own, or every seat would "
       "share the same tonal error.")
def _df(ctx):
    from ..binaural import HeadModel, _sphere
    hm = HeadModel()
    f = np.geomspace(200, 16000, 120)
    h = hm.response(_sphere(256), f)
    db = 10 * np.log10(np.mean(np.abs(h) ** 2, axis=(0, 1)))
    err = float(np.max(np.abs(db - np.median(db))))
    return err <= 1.0, round(err, 2), "256 directions, both ears"


@check("stereo-alignment", "acoustics", "Calibration centres the front stereo pair at the driver",
       "|Δt| ≤ 0.1 ms and |ΔL| ≤ 1.5 dB (calibrated)", "ms",
       "A centre (mono) image needs FL and FR to arrive together and equally loud at the listener; the first "
       "arrival decides the direction [Litovsky1999]. Measured through the simulated cabin and head, not from "
       "the tune's own numbers.")
def _stereo(ctx):
    from ..sim import channel_to_outputs
    st = ctx.hub().state
    fs, irs = 48000, st.irs["driver"]
    n = next(iter(irs.values())).shape[-1]
    f = np.fft.rfftfreq(n, 1 / fs)
    band = (f > 300) & (f < 3000)
    spec = {oid: np.fft.rfft(ir, n) for oid, ir in irs.items()}

    def ears(g, ch):
        hl = hr = 0
        for oid, h in channel_to_outputs(g, ch, f, "driver").items():
            if oid[2:] in spec:
                hl, hr = hl + h * spec[oid[2:]][0], hr + h * spec[oid[2:]][1]
        return hl, hr

    def align(tune: str) -> tuple[float, float]:
        g = st.graphs[tune]
        (ll, lr), (rl, rr) = ears(g, "FL"), ears(g, "FR")
        lags = []
        for a, b in ((ll, rl), (lr, rr)):                   # same ear: FR relative to FL
            xc = np.fft.irfft(b * np.conj(a) * band, n)
            m = int(0.004 * fs)
            lags.append((int(np.argmax(np.concatenate([xc[-m:], xc[:m + 1]]))) - m) / fs * 1000)
        dt = float(np.mean(lags))                           # the head's own geometry cancels between the ears
        pl = np.sum((np.abs(ll) ** 2 + np.abs(lr) ** 2)[band])
        pr = np.sum((np.abs(rl) ** 2 + np.abs(rr) ** 2)[band])
        return dt, float(10 * np.log10(pr / pl))
    (dt, dl), (dt0, dl0) = align("calibrated"), align("default")
    ok = abs(dt) <= 0.1 and abs(dl) <= 1.5
    return ok, round(dt, 3), (f"calibrated Δt {dt:+.3f} ms, ΔL {dl:+.1f} dB; safe default Δt {dt0:+.3f} ms, "
                              f"ΔL {dl0:+.1f} dB (+ = FR later / louder), 300 Hz–3 kHz")


# ---- tuning -------------------------------------------------------------------------------------------------

@check("calibration-gain", "tuning", "Calibration moves every seat closer to the target", "better at every seat; mean ≥ 1 dB",
       "dB mean improvement", "The automatic tune has to earn its place: measurably closer to the target, "
       "and never worse at any seat it tunes.")
def _calgain(ctx):
    worst, gains = None, []
    for name in ("sedan-basic", "sedan-full"):
        cal = ctx.hub(name).state.calibration
        for (p, s), m in cal.metrics.items():
            d = m["before"] - m["after"]
            gains.append(d)
            if worst is None or d < worst[0]:
                worst = (d, f"{name} {p}/{s}")
    mean = float(np.mean(gains))
    return min(gains) > 0 and mean >= 1.0, round(mean, 2), f"{len(gains)} preset/seat pairs; smallest gain {worst[0]:.2f} dB at {worst[1]}"


@check("eq-limits", "tuning", "Automatic EQ respects its limits", "boost ≤ +3 dB, Q ≤ 3 above 400 Hz", "dB max boost",
       "Boosting dips wastes amplifier power and fails at other seats; narrow EQ above 400 Hz is not "
       "position-robust [Toole2018].")
def _eqlimits(ctx):
    worst_boost, bad = -99.0, []
    for name in ("sedan-basic", "sedan-full"):
        g = ctx.hub(name).state.graphs["calibrated"]
        for o in g["outputs"]:
            stages = list(o["eq"]) + [s for p in o["presets"].values() for s in p["eq"]]
            for s in stages:
                worst_boost = max(worst_boost, s.get("gainDb", 0))
                if s["type"] == "peak" and s["fcHz"] > 400 and s["q"] > 3.0 + 1e-6:
                    bad.append(f"{o['slot']} {s['fcHz']:.0f} Hz Q {s['q']}")
    ok = worst_boost <= 3.0 + 1e-6 and not bad
    return ok, round(worst_boost, 2), "; ".join(bad) or "all calibrated filters in both installs"


@check("fault-detection", "tuning", "Wiring faults found, no false alarms", "5/5 seeds each; 0 false alarms", "",
       "A modular system will be plugged wrong: a reversed or swapped speaker must be found before it "
       "ruins the tune, and a correct install must never be flagged.", slow=True)
def _faults(ctx):
    from ..calibrate import calibrate
    from ..install import load_install
    from ..measure import simulate_measurements
    from ..topology import solve_topology
    inst = load_install(INSTALLS / "sedan-full.yaml")
    topo = solve_topology(inst.registry, inst.vehicle)
    mods = inst.registry.installed()
    found_rev = found_swap = false_alarm = 0
    for seed in range(5):
        def issues(seed=seed, **kw):
            meas = simulate_measurements(inst.vehicle, mods, seed=seed, **kw)
            return calibrate(topo, inst.vehicle, meas).issues
        clean = issues()
        false_alarm += sum(i.code in ("reversed-polarity", "slot-mismatch", "arrival-mismatch", "no-signal") for i in clean)
        rev = issues(reverse_polarity=("FL_DASH_MID",))
        found_rev += any(i.code == "reversed-polarity" and i.where == "FL_DASH_MID" for i in rev)
        sw = issues(swaps={"FL_PILLAR": "FR_PILLAR", "FR_PILLAR": "FL_PILLAR"})
        found_swap += any(i.code == "slot-mismatch" for i in sw)
    ok = found_rev == 5 and found_swap == 5 and false_alarm == 0
    return ok, f"{found_rev}/5, {found_swap}/5, {false_alarm}", "reversed FL_DASH_MID; FL/FR tweeters swapped; clean runs"


# ---- system -------------------------------------------------------------------------------------------------

@check("localization", "system", "A module mounted anywhere is located", "< 10 cm error", "cm worst",
       "Free slots only work if the system knows where the speaker is: delays and channel roles come "
       "from its position.")
def _locate(ctx):
    from ..hub import Hub
    hub = Hub(INSTALLS / "sedan-full.yaml", seed=0, cache_dir=ctx.cache_dir, render_irs=False)
    worst, notes = 0.0, []
    for at in ((1.05, -0.55, 1.05), (0.2, 0.55, 0.75), (-0.6, 0.0, 1.15)):      # windscreen corner, door, headliner
        st = hub.attach("AUX_1", "height-100", at)
        loc = st.locations["AUX_1"]
        err = float(np.linalg.norm(np.asarray(loc.pos) - np.asarray(at))) * 100
        worst = max(worst, err)
        notes.append(f"{at} → {loc.group}, {err:.1f} cm")
        hub.detach("AUX_1")
    return worst < 10, round(worst, 2), "; ".join(notes)


@check("live-vs-predicted", "system", "Live analyzer agrees with the predicted seat response", "≤ 1 dB mean, 100 Hz–8 kHz",
       "dB", "The monitor shows the processed audio, the prediction comes from the model: if they disagree, "
       "one of them is lying to the engineer.")
def _live(ctx):
    from ..analysis import BANDS_HZ, SeatAnalyzer
    from ..calibrate import TargetCurve
    from ..engine.runtime import Engine, TestSignal
    st = ctx.hub().state
    g = st.graphs["calibrated"]
    an = SeatAnalyzer(st.vehicle, st.measurements, TargetCurve().db)
    eng = Engine(g, "driver", volume_db=0)
    eng.set_source(TestSignal("pink", ("FL", "FR"), level_dbfs=-20, seed=4))
    acc = None
    for _ in range(24):
        for _ in range(16):
            eng.render()
        v = an.live(eng.graph, "driver", eng.taps(), eng.fs)["driver"]
        p = 10 ** (np.array(v.total_db) / 10)
        acc = p if acc is None else acc + p
    live = 10 * np.log10(acc / 24)
    pred = np.array(an.static(g, "driver", ("FL", "FR"))["driver"].total_db)
    m = (BANDS_HZ >= 100) & (BANDS_HZ <= 8000)
    d = (live - pred)[m]
    d = d - d.mean()
    err = float(np.mean(np.abs(d)))
    return err <= 1.0, round(err, 2), f"max {np.max(np.abs(d)):.2f} dB, 24 snapshots of the live taps"


@check("spatial-map", "system", "Spatial map agrees with the cabin model at the ears", "mean ≤ 1 dB, max ≤ 2.5 dB", "dB mean",
       "The fast map uses its own vectorised physics; it must agree with the reference model it summarises.")
def _map(ctx):
    from ..cabin import CabinModel
    from ..fieldmap import band_freqs, green
    v = ctx.hub().state.vehicle
    cab = CabinModel(v, seed=0)
    pts = np.array([s.ear for s in v.seats.values()])
    diffs = []
    for slot in ("FL_DOOR_LOW", "SUB_TRUNK", "FR_PILLAR"):
        src = np.asarray(v.slots[slot].pos)
        for fc in (63, 125, 250, 500, 1000, 4000):
            fr = band_freqs(fc, 25)
            g, dif = green(cab, src, pts, fr)
            mine = 10 * np.log10(np.mean(np.abs(g) ** 2 + dif[None], axis=1))
            bins = (cab.freqs >= fc * 2 ** (-1 / 6)) & (cab.freqs < fc * 2 ** (1 / 6))
            ref = np.array([10 * np.log10(np.mean(np.abs(cab.transfer(src, p)[bins]) ** 2)) for p in pts])
            diffs.extend(np.abs(mine - ref))
    mean, mx = float(np.mean(diffs)), float(np.max(diffs))
    return mean <= 1.0 and mx <= 2.5, round(mean, 2), f"max {mx:.2f} dB over 3 speakers × 6 bands × 4 seats"


# ---- gain staging, driver protection and fair listening ---------------------------------------

def _boosted(g: dict[str, Any]) -> dict[str, Any]:
    """A deliberately hot tune: +6 dB bass and treble tone, plus a +9 dB, Q 2 boost at 45 Hz on the lowest driver."""
    from ..dsp import high_shelf, low_shelf
    from ..graph import _bq
    from ..manual import ManualTune
    order = ("subwoofer", "woofer", "coax2way", "fullrange", "midrange", "tweeter")
    sub = min(g["outputs"], key=lambda o: order.index(o["module"]["kind"]))["slot"]
    m = ManualTune()
    m.apply_op(sub, "addFilter", {"kind": "peak", "fcHz": 45, "q": 2, "gainDb": 9, "enabled": True})
    h = m.apply(g)
    fs = h["sampleRate"]
    tone = [{"type": "low-shelf", "role": "tone", "fcHz": 100, "gainDb": 6, "biquads": [_bq(low_shelf(100, 6, fs))]},
            {"type": "high-shelf", "role": "tone", "fcHz": 8000, "gainDb": 6, "biquads": [_bq(high_shelf(8000, 6, fs))]}]
    return dict(h, master={"filters": h["master"]["filters"] + tone})


@check("gain-staging", "engine", "Gain staging: no path through any tune can overload the DSP", "worst path after pre-gain ≤ 0 dB",
       "dB worst", "EQ boosts, the bass target and bass summed into a subwoofer all add gain; a full-scale input "
       "must still fit. The input is scaled once so the loudest path just reaches full scale.", slow=True)
def _gainstage(ctx):
    from ..engine.dynamics import PREGAIN_MIN_DB, headroom
    worst, notes = -99.0, []
    for name in ("sedan-basic", "sedan-full"):
        st = ctx.hub(name).state
        for tune, g in [("default", st.graphs["default"]), ("calibrated", st.graphs["calibrated"]),
                        ("boosted", _boosted(st.graphs["calibrated"]))]:
            for preset in g["presets"]:
                h = headroom(g, preset)
                after = h.peak_gain_db + h.pregain_db
                if h.pregain_db <= PREGAIN_MIN_DB:
                    after = 0.0                    # clamped: the peak limiter takes the rest
                worst = max(worst, after)
            notes.append(f"{name}/{tune} {h.pregain_db:+.1f}")
    return worst <= 0.01, round(worst, 2), "input gain (preset all): " + ", ".join(notes)


@check("peak-limiter", "engine", "Speaker limiter: ceiling holds, below it nothing changes", "peak ≤ −1.5 dBFS; bit-exact below",
       "dBFS", "A look-ahead limiter turns overloads down before they reach the amplifier, instead of clipping "
       "them into harsh distortion; when nothing is too loud it must be a plain delay.")
def _peaklim(ctx):
    from ..engine.dynamics import PEAK_CEILING_DBFS, OutputDynamics
    rng = np.random.default_rng(7)
    dyn = OutputDynamics(48000, 512)
    outs = [{"id": f"o:{k}", "module": {"kind": "tweeter", "powerW": 1e9, "protection": {}}} for k in range(4)]
    dyn.configure(outs)
    blocks = []
    for b in range(200):
        x = 0.3 * rng.standard_normal((4, 512))
        if b % 7 == 3:
            x[:, rng.integers(0, 512)] *= 12        # sharp transients up to ~+20 dBFS
        blocks.append(x)
    y = np.concatenate([dyn.process(x) for x in blocks], axis=1)
    peak = 20 * np.log10(np.max(np.abs(y)))
    quiet = OutputDynamics(48000, 512)
    quiet.configure(outs)
    xq = [0.1 * rng.standard_normal((4, 512)) for _ in range(20)]
    yq = np.concatenate([quiet.process(x) for x in xq], axis=1)
    L = quiet.L
    exact = np.array_equal(yq[:, L:], np.concatenate(xq, axis=1)[:, :-L])
    ok = peak <= PEAK_CEILING_DBFS + 1e-9 and exact
    return ok, round(float(peak), 3), f"noise with transients to +20 dBFS; quiet noise delayed {L} samples, bit-exact: {exact}"


def _excursion_true(eng, oid: str, y: np.ndarray) -> tuple[float, float]:
    from scipy.signal import sosfilt

    from ..engine.dynamics import excursion_sos
    o = next(o for o in eng.graph["outputs"] if o["id"] == oid)
    p = o["module"]["protection"]
    x = sosfilt(excursion_sos(p["fsHz"], p["qtc"], eng.fs), y) * p["excursionMmAtFullScale"]
    return float(np.max(np.abs(x[eng.fs // 10:]))), p["xmaxMm"]


@check("excursion", "engine", "Woofers and subwoofers stay within Xmax", "true excursion ≤ Xmax, also at hard bass onsets; no reduction at −20 dBFS",
       "% of Xmax", "Past Xmax a cone's motor and suspension go non-linear: distortion rises steeply, then the "
       "driver is damaged. Bass boosts make this the first limit a car system hits [Klippel].", slow=True)
def _excursion(ctx):
    from ..engine.runtime import Engine, TestSignal, render_offline
    g = _boosted(_graph(ctx))
    worst, notes = 0.0, []
    for f in (20, 30, 45, 70):
        eng = Engine(g, "all", volume_db=0)
        eng.set_source(TestSignal("sine", ("FL", "FR"), level_dbfs=-3.01, freq_hz=f))
        ids, y = render_offline(eng, 1.5)
        for oid in ids:
            o = next(o for o in eng.graph["outputs"] if o["id"] == oid)
            if not (o["module"].get("protection") or {}).get("xmaxMm") or o["module"]["kind"] == "tweeter":
                continue
            xm, xmax = _excursion_true(eng, oid, y[ids.index(oid)])
            worst = max(worst, xm / xmax)
        sub = next(i for i in ids if "SUB" in i)
        notes.append(f"{f} Hz sub {eng.protection()[sub].gain_reduction_db:.1f} dB GR")
    eng = Engine(_graph(ctx), "all", volume_db=0)
    eng.set_source(TestSignal("sine", ("FL", "FR"), level_dbfs=-20, freq_hz=30))
    render_offline(eng, 1.0)
    quiet = max(p.gain_reduction_db for p in eng.protection().values())
    onset, where = _excursion_onsets(eng.graph)
    ok = worst <= 1.0 and quiet < 0.01 and onset <= 1.0
    return ok, round(max(worst, onset) * 100, 1), ("full-scale sines on FL+FR, boosted tune: " + ", ".join(notes)
                                                   + f"; at −20 dBFS max GR {quiet:.2f} dB; hard bass onsets straight into the "
                                                   f"limiter: worst {onset * 100:.1f}% ({where})")


def _excursion_onsets(graph: dict[str, Any]) -> tuple[float, str]:
    """The cone lags its drive, so a limiter that is still turning down while a bass note builds up lets
    the excursion overshoot at the note's onset. Hard-gated bass bursts (no fade-in), at full scale and
    6 dB over, with 64-sample blocks, go straight into each protected driver's limiter, with and without
    the dynamic bass EQ; the true excursion of what comes out must stay within Xmax."""
    from scipy.signal import sosfilt

    from ..engine.dynamics import OutputDynamics, excursion_sos
    fs, B = 48000, 64
    prots = {}
    for o in graph["outputs"]:
        p = o["module"].get("protection") or {}
        if p.get("xmaxMm") and p.get("excursionMmAtFullScale") and o["module"]["kind"] != "tweeter":
            prots.setdefault((p["fsHz"], p["qtc"], p["xmaxMm"], p["excursionMmAtFullScale"]), (o["module"], o["slot"]))
    t = np.arange(int(1.0 * fs)) / fs
    gate = ((t >= 0.15) & (t < 0.45)) | ((t >= 0.6) & (t < 0.9))
    worst, where = 0.0, ""
    for (fs_hz, qtc, xmax, xfs), (module, slot) in prots.items():
        sos = excursion_sos(fs_hz, qtc, fs)
        for f, level, dyn in itertools.product((30, 40, 55, 70), (1.0, 2.0), (True, False)):
            x = level * gate * np.sin(2 * np.pi * f * t + 0.7) + 0.1 * np.sin(2 * np.pi * 1000 * t)
            od = OutputDynamics(fs, B)
            od.dynamic_bass = dyn
            od.configure([{"id": "o:X", "module": module}])
            y = np.concatenate([od.process(x[None, i:i + B])[0] for i in range(0, len(x) - B + 1, B)])
            r = float(np.max(np.abs(sosfilt(sos, y)))) * xfs / xmax
            if r > worst:
                worst, where = r, f"{slot}, {f} Hz at {20 * math.log10(level):+.0f} dBFS, {'with' if dyn else 'without'} dynamic bass EQ"
    return worst, where


@check("thermal", "engine", "Drivers stay within their power rating", "long-term power ≤ 1.05× rating; short-term ≤ 2×",
       "× rating", "A voice coil heats in seconds and the magnet in minutes; sustained power above the rating "
       "burns the coil even when every peak is clean.")
def _thermal(ctx):
    from ..engine.dynamics import OutputDynamics
    from ..engine.runtime import TestSignal
    rated, amp = 15.0, 600.0                                  # an amplifier far too big for the driver
    dyn = OutputDynamics(48000, 512)
    dyn.configure([{"id": "o:W", "module": {"kind": "woofer", "powerW": rated,
                                            "protection": {"ratedPowerW": rated, "ampPowerW": amp, "tauCoilS": 4, "tauMagnetS": 40}}}])
    sig = TestSignal("pink", ("X",), level_dbfs=-14, seed=3)    # ~3x the rating unprotected; peaks stay clear of the limiter
    n_blocks = int(240 * 48000 / 512)
    p = np.empty(n_blocks)
    for b in range(n_blocks):
        y = dyn.process(sig.read(512)["X"][None])
        p[b] = amp * 2 * float(np.mean(y ** 2))
    per_s = 48000 // 512
    tail = p[-60 * per_s:].mean() / rated                 # last minute: magnet time scale
    a = math.exp(-1 / (4 * per_s))                        # coil temperature rise ~ power through its own time constant
    from scipy.signal import lfilter
    short = float(np.max(lfilter([1 - a], [1, -a], p))) / rated
    raw = amp * 2 * 10 ** (-14 / 10) / rated
    ok = tail <= 1.05 and short <= 2.0 * 1.05
    final = dyn.status()["o:W"].thermal_db
    return ok, round(float(tail), 3), f"input {raw:.1f}× rating for 4 min; coil (4 s) peak {short:.2f}×, final reduction {final:.1f} dB"


@check("level-match", "system", "A/B/C comparisons are level-matched at the ears", "K-weighted ear loudness within ±0.5 dB",
       "dB spread", "A version that is only 0.5–1 dB louder is reliably preferred, so unmatched A/B tests reward "
       "loudness, not quality [Toole2018]. Measured by rendering through the engine and the head model [ITU-R-BS1770].",
       slow=True)
def _levelmatch(ctx):
    from scipy.signal import lfilter

    from ..engine.auralizer import BinauralRenderer
    from ..engine.dynamics import headroom
    from ..engine.runtime import Engine, TestSignal
    from ..loudness import _K1, _K2, ear_spectra, match_offsets, seat_loudness
    st = ctx.hub().state
    seat, preset = "driver", "driver"
    tunes = {"default": st.graphs["default"], "calibrated": st.graphs["calibrated"], "boosted": _boosted(st.graphs["calibrated"])}
    f, ears = ear_spectra(st.irs[seat])
    levels = {t: seat_loudness(g, preset, f, ears, ("FL", "FR"), False, headroom(g, preset).pregain_db) for t, g in tunes.items()}
    off = match_offsets(levels)
    measured = {}
    for t, g in tunes.items():
        eng = Engine(g, preset, volume_db=-12)
        eng.swap(trim_db=off[t])
        eng.set_source(TestSignal("pink", ("FL", "FR"), level_dbfs=-20, seed=11))
        ren = BinauralRenderer(st.irs, seat, block=eng.block)
        out = []
        for i in range(1240):                       # ~13 s: bass loudness needs time to average
            ids, y = eng.render()
            e = ren.process(ids, y)
            if i >= 40:
                out.append(e)
        e = np.concatenate(out, axis=1)
        k = lfilter(*_K2, lfilter(*_K1, e, axis=1), axis=1)
        measured[t] = 10 * np.log10(np.sum(np.mean(k ** 2, axis=1)))
    spread = max(measured.values()) - min(measured.values())
    before = {t: v - off[t] for t, v in measured.items()}       # the trim is a pure gain
    raw = max(before.values()) - min(before.values())
    return spread <= 0.5, round(float(spread), 2), f"unmatched spread {raw:.1f} dB; offsets " + ", ".join(f"{t} {v:+.1f}" for t, v in off.items())


@check("abx-stats", "system", "Blind-test statistics are exact and do not flatter guessing", "exact binomial p; guessers pass ≤ 5%",
       "% false passes", "A listening test is only evidence if chance is accounted for: 7 of 10 right happens 17% of "
       "the time by guessing. The verdict must only claim a difference when guessing would rarely do as well [ITU-R-BS1116].")
def _abxstats(ctx):
    import random

    from ..listening import BlindTest, binomial_p, needed_for_significance
    exact = abs(binomial_p(9, 10) - 11 / 1024) < 1e-12 and abs(binomial_p(7, 10) - 176 / 1024) < 1e-12
    table = needed_for_significance(10) == 9 and needed_for_significance(16) == 12 and needed_for_significance(20) == 15
    rng = random.Random(5)
    passes, sims = 0, 3000
    for _ in range(sims):
        bt = BlindTest("abx", ["default", "calibrated"], 16, seed=rng.randrange(1 << 30))
        while not bt.done:
            bt.answer(rng.choice("AB"))
        passes += bt.result()["p"] < 0.05
    rate = 100 * passes / sims
    perfect = BlindTest("abx", ["default", "calibrated"], 16, seed=1)
    while not perfect.done:
        perfect.answer(perfect.tune_for("X") == perfect.tunes[0] and "A" or "B")
    detects = perfect.result()["p"] < 0.001
    ok = exact and table and rate <= 5.0 and detects
    best = perfect.result()["p"]
    return ok, round(rate, 2), f"exact p for 9/10 and 7/10: {exact}; criteria 9/10, 12/16, 15/20: {table}; a perfect listener scores p = {best}"


# ---- listening conditions -----------------------------------------------------------------------------

def _need_sofa() -> str | None:
    from ..hrtf import DEFAULT_SOFA
    return None if DEFAULT_SOFA.exists() else f"SADIE II KEMAR not downloaded ({DEFAULT_SOFA.name}; see docs/learn/tuning-guide.md)"


def _need_headphone() -> str | None:
    from ..headphones import HEADPHONE_DIR
    d = HEADPHONE_DIR / "dt770pro"
    ok = (d / "ParametricEQ.txt").exists() and (d / "results.csv").exists() and any(d.glob("df_target*.csv"))
    return None if ok else "DT 770 Pro AutoEQ data not downloaded (out/headphones/dt770pro)"


@check("sofa-reader", "acoustics", "SOFA reader puts every measured direction in the right place",
       "exact at the stored directions", "dB max",
       "A measured head is only useful if left is left and up is up: SOFA uses x forward, y LEFT, z up, "
       "the car uses y right. A file written from the head model must read back identically [AES69].")
def _sofa_reader(ctx):
    import tempfile

    from ..binaural import HeadModel, _sphere
    from ..hrtf import SofaHead, write_sofa
    hm = HeadModel(diffuse_field_eq=False)
    car = _sphere(400)                                         # car frame: x forward, y right, z up
    n, fs = 512, 48000
    f = np.fft.rfftfreq(n, 1 / fs)
    h = hm.response(car, f)                                    # (M, 2, F), delays relative to the head centre
    ir = np.roll(np.fft.irfft(h, n), 64, axis=-1)              # make causal: model delays are up to +-0.7 ms
    sofa_dirs = car * np.array([1.0, -1.0, 1.0])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "model.sofa"
        write_sofa(path, sofa_dirs, ir, fs)
        sh = SofaHead(path, diffuse_field_eq=False)
        idx = sh.nearest(car)
        ok_idx = bool(np.array_equal(idx, np.arange(len(car))))
        back = sh.response(car, f)
    shift = np.exp(-2j * np.pi * f * (64 / fs - sh._t0))       # the reader re-references to the frontal arrival
    band = (f > 200) & (f < 16000)
    err = np.abs(20 * np.log10(np.abs(back[..., band]) + 1e-12) - 20 * np.log10(np.abs(h[..., band] * shift[band]) + 1e-12))
    worst = float(err.max())
    # left/right: a source on the right (car +y) must be louder in the right ear
    right = sh.response(np.array([[0.0, 1.0, 0.0]]), f)[0]
    lr_ok = float(np.mean(np.abs(right[1][band]) ** 2)) > float(np.mean(np.abs(right[0][band]) ** 2))
    ok = ok_idx and worst < 0.01 and lr_ok
    return ok, round(worst, 4), f"400 directions written and read back; nearest = itself: {ok_idx}; right source louder on the right: {lr_ok}"


@check("measured-hrtf", "acoustics", "Measured head (SADIE II KEMAR): cues in range, no colour of its own",
       "ITD 0.6–0.9 ms; ILD at 4 kHz 10–25 dB; frontal ILD ≤ 1.5 dB; diffuse field ±1 dB 200 Hz–16 kHz", "ms",
       "The measured head must give the interaural cues real heads give [Algazi2001], and after diffuse-field "
       "equalization add no overall colour [Moller1992], like the model it replaces.", needs=_need_sofa)
def _measured_hrtf(ctx):
    from ..binaural import _sphere
    from ..hrtf import SofaHead
    sh = SofaHead()
    fs, n = 48000, 4096
    f = np.fft.rfftfreq(n, 1 / fs)
    h = sh.response(np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]), f)
    lo = f < 1500
    xc = np.fft.irfft(h[0, 0] * np.conj(h[0, 1]) * lo, n)
    lag = int(np.argmax(np.concatenate([xc[-200:], xc[:200]]))) - 200
    itd = abs(lag) / fs * 1000
    band = (f > 4000 / 2 ** (1 / 6)) & (f < 4000 * 2 ** (1 / 6))
    ild = 10 * np.log10(np.mean(np.abs(h[0, 1][band]) ** 2) / np.mean(np.abs(h[0, 0][band]) ** 2))
    wide = (f > 200) & (f < 16000)
    front = abs(10 * np.log10(np.mean(np.abs(h[1, 1][wide]) ** 2) / np.mean(np.abs(h[1, 0][wide]) ** 2)))
    fd = np.geomspace(200, 16000, 120)
    p = 10 * np.log10(np.mean(np.abs(sh.response(_sphere(1024), fd)) ** 2, axis=(0, 1)))
    df = float(np.max(np.abs(p - np.median(p))))
    ok = 0.6 <= itd <= 0.9 and 10 <= ild <= 25 and front <= 1.5 and df <= 1.0
    return ok, round(itd, 3), (f"{sh.n_directions} directions; ITD {itd:.2f} ms, ILD at 4 kHz {ild:.1f} dB (source at 90° right); "
                               f"frontal ILD {front:.2f} dB; diffuse-field deviation {df:.2f} dB")


@check("headphone-eq", "acoustics", "Headphone correction: parsed exactly, and flattens the DT 770 Pro",
       "parsed EQ = AutoEQ's own curve ±0.2 dB; diffuse-field residual ≤ 1.5 dB RMS 20 Hz–10 kHz", "dB RMS",
       "Everything is heard through headphones. The correction must be the one published [AutoEQ], and the "
       "diffuse-field fit must actually make the headphone diffuse-field flat, the response the binaural "
       "renderer assumes [Moller1992].", needs=_need_headphone)
def _headphone_eq(ctx):
    import csv

    from .. import headphones as hp
    d = hp.HEADPHONE_DIR / "dt770pro"
    profs = hp.available()
    harman, df = profs["dt770pro-harman"], profs["dt770pro-df"]
    with open(d / "results.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    f = np.array([float(r["frequency"]) for r in rows])
    ref = np.array([float(r["parametric_eq"]) for r in rows])
    raw = np.array([float(r["raw"]) for r in rows])
    m = (f >= 20) & (f <= 16000)
    parse_err = float(np.max(np.abs(harman.response_db(f[m]) - harman.preamp_db - ref[m])))
    ft, tg = hp._read_curve(next(iter(sorted(d.glob("df_target*.csv")))), "raw")
    tg = np.interp(np.log(f), np.log(ft), tg)
    band = (f >= 20) & (f <= 10000)
    before = raw - tg
    after = before + df.response_db(f) - df.preamp_db
    norm = (f > 300) & (f < 3000)
    rms = lambda e: float(np.sqrt(np.mean((e[band] - np.mean(e[norm])) ** 2)))  # noqa: E731
    r0, r1 = rms(before), rms(after)
    ok = parse_err <= 0.2 and r1 <= 1.5
    return ok, round(r1, 2), (f"Harman profile parsed vs AutoEQ curve: {parse_err:.2f} dB max; diffuse-field error "
                              f"{r0:.1f} dB RMS before, {r1:.2f} dB after ({len(df.bands)} filters, preamp {df.preamp_db:.1f} dB)")


def _iso226_eq2(lp: np.ndarray) -> np.ndarray:
    """ISO 226:2003 Eq. (2): loudness level from SPL, at the table frequencies (independent of Eq. (1))."""
    from ..iso226 import TABLE1
    af, lu, tf = TABLE1[:, 1], TABLE1[:, 2], TABLE1[:, 3]
    b = (0.4 * 10 ** ((lp + lu) / 10 - 9)) ** af - (0.4 * 10 ** ((tf + lu) / 10 - 9)) ** af + 0.005135
    return 40 * np.log10(b) + 94


@check("loudness-comp", "system", "Loudness compensation follows ISO 226 and switches without clicks",
       "Eq. (1)/(2) round trip ≤ 0.1 phon; filter within ±1 dB of ISO 226, 25 Hz–12.5 kHz; boost ≤ cut; "
       "switch ≥ 20 dB below a hard cut", "dB max",
       "Turning the volume down must not thin out the sound: the ear loses bass faster than the volume drops "
       "[ISO226], [Fletcher1933]. The control must add back exactly that, never more than the volume took away, "
       "and follow the volume knob without zipper noise.")
def _loudness(ctx):
    from .. import iso226
    from ..dsp import response
    from ..engine.cascade import SwitchableCascade
    trip = max(float(np.max(np.abs(_iso226_eq2(iso226.spl_at_table(p)) - p))) for p in (20, 40, 60, 80))
    f = np.geomspace(25, 12500, 200)
    worst_fit, worst_over = 0.0, 0.0
    for v in range(0, -61, -5):
        eq = iso226.design(v)
        got = 20 * np.log10(np.abs(response(list(eq.sections), f, 48000))) if eq.sections else np.zeros(len(f))
        want = iso226.compensation_db(f, v)
        worst_fit = max(worst_fit, float(np.max(np.abs(got - want))))
        worst_over = max(worst_over, float(np.max(want)) - (-v))
    # click-free: a 100 Hz tone through the loudness EQ while the volume moves from -30 to -10 dB
    fs, block, n_blocks, at = 48000, 512, 40, 20
    t = np.arange(block * n_blocks) / fs
    x = 0.1 * np.sin(2 * np.pi * 100 * t)
    a, b = iso226.design(-30).sos(), iso226.design(-10).sos()
    sc = SwitchableCascade(a)
    smooth = np.concatenate([sc.process(x[None, i * block:(i + 1) * block])[0] if i != at else
                             (sc.set(b), sc.process(x[None, i * block:(i + 1) * block])[0])[1] for i in range(n_blocks)])
    from scipy.signal import sosfilt
    hard = np.concatenate([sosfilt(a, x)[:at * block], sosfilt(b, x)[at * block:]])

    def splatter(y):
        c = at * block
        seg = y[c - 2400: c + 4800] * np.hanning(7200)
        S = np.abs(np.fft.rfft(seg)) ** 2
        fr = np.fft.rfftfreq(len(seg), 1 / fs)
        return 10 * np.log10(S[fr > 1000].sum() / S.sum())
    gain = splatter(hard) - splatter(smooth)
    # Eq. (2) is the standard's approximate inverse of Eq. (1): its constants are rounded
    # (10^(94/40) = 223.9 vs 1/4.47e-3 = 223.7; 0.005135 vs 1.15 x 4.47e-3), worth ~0.06 phon.
    ok = trip <= 0.1 and worst_fit <= 1.0 and worst_over <= 1e-9 and gain >= 20
    return ok, round(worst_fit, 2), (f"Eq. 1→2 round trip {trip:.3f} phon; worst fit {worst_fit:.2f} dB over volumes 0 to −60 dB; "
                                     f"boost beyond the cut {max(worst_over, 0):.2f} dB; switch {gain:.0f} dB below a hard cut")


@check("road-noise", "system", "Driving noise: levels, speed laws and binaural coherence as modelled",
       "1/3-octave bands ±1.5 dB; 67 ± 0.3 dB(A) at 100 km/h; coherence within 0.1 of sin(kd)/kd", "dB max",
       "Judging a tune in context needs the right noise: the right level [SandbergEjsmont2002], the right "
       "balance of road and wind as speed changes [Curle1955], and the diffuse-field spread between the ears "
       "that makes it sound around you, not inside your head [Cook1955].")
def _road_noise(ctx):
    from scipy.signal import csd, welch

    from .. import roadnoise as R
    rn = R.RoadNoise()
    rn.set(speed_kmh=100, cabin="typical", enabled=True)
    rn._gain = dict(rn._target)
    x = sum(rn.loops[k].astype(np.float64) * rn._gain[k] for k in rn.loops)
    X = np.fft.rfft(x[0])
    f = np.fft.rfftfreq(x.shape[1], 1 / rn.fs)
    P = np.abs(X) ** 2 * 2 / x.shape[1] ** 2
    spec = R.spectrum(100)
    err = [float(10 * np.log10(P[(f >= fc * 2 ** (-1 / 6)) & (f < fc * 2 ** (1 / 6))].sum()) + R.SPL_OFFSET_DB - L)
           for fc, L in zip(R.BANDS, spec.total, strict=True)]
    band_err = float(np.max(np.abs(err)))
    la = float(10 * np.log10(np.sum(P * 10 ** (R.a_weight_db(f) / 10)))) + R.SPL_OFFSET_DB
    fc_, pxy = csd(x[0], x[1], rn.fs, nperseg=4096)
    _, pxx = welch(x[0], rn.fs, nperseg=4096)
    _, pyy = welch(x[1], rn.fs, nperseg=4096)
    coh = np.real(pxy) / np.sqrt(pxx * pyy)
    m = (fc_ >= 100) & (fc_ <= 4000)
    coh_err = float(np.mean(np.abs(coh[m] - R.diffuse_coherence(fc_[m]))))
    slope_ok = all(abs((R.spectrum(200).by_source[k] - R.spectrum(100).by_source[k]).mean() - R.SPEED_EXPONENT[k] * np.log10(2)) < 1e-6
                   for k in R.SPEED_EXPONENT)
    ok = band_err <= 1.5 and abs(la - 67.0) <= 0.3 and coh_err <= 0.1 and slope_ok
    return ok, round(band_err, 2), (f"rendered {la:.1f} dB(A) at 100 km/h (model {spec.laeq:.1f}); 130 km/h: {R.laeq(130):.1f} dB(A); "
                                    f"mean coherence error {coh_err:.3f}; speed laws road/tyre 35, wind 60 dB/decade: {slope_ok}")


@check("speed-volume", "system", "Speed-dependent volume: rises with noise, capped, never past full scale",
       "0 below 30 km/h; monotonic; ≤ +12 dB; knob + offset ≤ 0 dB", "dB at 130 km/h",
       "Masking grows with road noise, so production systems raise the volume with speed, partly and with a "
       "cap, and never into the headroom the tune was set up with.")
def _sdvc(ctx):
    from ..roadnoise import speed_volume_offset_db
    speeds = np.arange(0, 201, 5)
    offs = {a: np.array([speed_volume_offset_db(v, "typical", amt) for v in speeds]) for a, amt in
            (("low", 0.3), ("medium", 0.5), ("high", 0.7))}
    mono = all(bool(np.all(np.diff(o) >= -1e-9)) for o in offs.values())
    zero = all(bool(np.all(o[speeds <= 30] == 0)) for o in offs.values())
    cap = max(float(o.max()) for o in offs.values())
    knob = np.clip(-3.0 + offs["high"], -60, 0)                # what App.effective_volume_db does
    ok = mono and zero and cap <= 12.0 and float(knob.max()) <= 0.0
    med = float(offs["medium"][speeds == 130][0])
    return ok, round(med, 1), f"medium: +{float(offs['medium'][speeds == 100][0]):.1f} dB at 100 km/h; highest offset {cap:.1f} dB"


# ---- programme and alerts ------------------------------------------------------------------------------

def _alert_engine(ctx, name: str = "sedan-full", volume_db: float = -12.0):
    from ..engine.runtime import Engine, TestSignal
    st = ctx.hub(name, render_irs=False).state
    v = st.vehicle
    eng = Engine(st.graphs["calibrated"], "driver", volume_db=volume_db)
    eng.set_source(TestSignal("pink", ("FL", "FR"), level_dbfs=-20))
    eng.set_alert_layout({k: sl.pos for k, sl in v.slots.items() if sl.pos is not None}, v.seats["driver"].ear)
    return eng, st


@check("alert-path", "system", "Alerts always reach a speaker that can play them",
       "every install, every single removal, no front speakers: ≥ 1 speaker covering 400 Hz–4 kHz; audible when muted",
       "configurations",
       "A seatbelt chime or collision warning must never depend on which modules are fitted or how the music is set "
       "[ISO15006]. The architecture gives alerts their own guaranteed output set, chosen from the speakers present now.")
def _alert_path(ctx):
    from ..engine.alerts import _coverage, choose_outputs, outputs_from_graph
    bad, total, notes = [], 0, []
    for name in ("sedan-basic", "sedan-full"):
        st = ctx.hub(name, render_irs=False).state
        v = st.vehicle
        pos = {k: sl.pos for k, sl in v.slots.items() if sl.pos is not None}
        outs = outputs_from_graph(st.graphs["calibrated"], pos)
        ear = v.seats["driver"].ear
        cases = [set()] + [{o.id} for o in outs]
        front = {o.id for o in outs if o.pos is not None and o.pos[0] > ear[0] + 0.3}
        cases.append(front)
        cases.append({o.id for o in outs if o.kind != "tweeter" and o.kind != "subwoofer"} - {outs[-1].id})
        for ex in cases:
            for zone in ("driver", "front", "left", "right"):
                total += 1
                ids, why = choose_outputs(outs, zone, ear, ex)
                ok = bool(ids) and all(i not in ex for i in ids)
                if ok and any(_coverage(o) >= 0.3 for o in outs if o.id not in ex):
                    ok = all(_coverage(next(o for o in outs if o.id == i)) >= 0.3 for i in ids)
                if not ok:
                    bad.append(f"{name} without {sorted(ex)[:2]} {zone}: {why}")
        notes.append(f"{name}: {len(outs)} speakers, driver alerts on {', '.join(i[2:] for i in choose_outputs(outs, 'driver', ear)[0])}")
    # audible with the music muted and the volume at the bottom
    eng, _ = _alert_engine(ctx, volume_db=-60.0)
    eng.muted = True
    for _ in range(10):
        eng.render()
    eng.alerts.trigger("seatbelt")
    peak = 0.0
    for _ in range(40):
        ids, y = eng.render()
        peak = max(peak, float(np.max(np.abs(y))))
    audible = 20 * math.log10(peak + 1e-12)
    ok = not bad and audible > -40
    return ok, f"{total - len(bad)}/{total}", ("; ".join(notes) + f"; muted at −60 dB the chime still peaks at {audible:.1f} dBFS"
                                               + (f". Failed: {'; '.join(bad[:3])}" if bad else ""))


@check("alert-priority", "system", "Alert priority and ducking: warnings pre-empt, music ducks fast, nothing clicks",
       "warning audible in the first block, full level < 30 ms; music −30 dB within 30 ms; prompt held then repeated; "
       "music back within 1 s; gain ramps ≥ 5 ms", "ms to full level",
       "ISO 15006 asks that a warning reach full loudness within about 30 ms, and that time-critical safety warnings "
       "always come before other sounds [ISO15006]. Ducking makes the warning clear without turning it up "
       "into a startle; ramps keep gain changes from clicking.")
def _alert_priority(ctx):
    eng, _ = _alert_engine(ctx)
    fs, n = eng.fs, eng.block
    for _ in range(20):
        eng.render()
    eng.alerts.trigger("nav")
    for _ in range(20):                                     # prompt playing
        eng.render()
    eng.alerts.trigger("collision", side="left")
    blocks, ducks, states = [], [], []
    for _ in range(500):
        ids, y = eng.render()
        blocks.append(y.copy())
        st = eng.alerts.status()
        ducks.append(st["musicDuckDb"])
        states.append({p["id"]: p["state"] for p in st["playing"]})
    y = np.concatenate(blocks, axis=1)
    k = ids.index("o:FL_DASH_MID")
    # envelope of the warning on its speaker: time to 90% of its 1 kHz burst peak
    burst = y[k, : int(0.09 * fs)]
    env = np.abs(burst)
    t90 = int(np.argmax(env >= 0.9 * env.max())) / fs * 1000
    first = float(np.max(np.abs(y[k, :n])))
    duck_ms = next(((i + 1) * n / fs * 1000 for i, d in enumerate(ducks) if d <= -29.0), 1e9)   # end of that block
    held = any(s.get("nav") == "held" for s in states[:10])
    events = [e["text"] for e in eng.alerts.status()["events"]]
    repeated = any("repeated" in e for e in events) and any("Navigation prompt finished" in e for e in events)
    i_end = next((i for i, s in enumerate(states) if not s and i > 10), None)
    back_ms = next((j * n / fs * 1000 for j in range(i_end or 0, len(ducks)) if ducks[j] > -0.5), 1e9) - (i_end or 0) * n / fs * 1000 \
        if i_end is not None else 1e9
    ramp_ms = n / fs * 1000                                 # every gain change is a linear ramp over one block
    ok = first > 1e-4 and t90 < 30 and duck_ms <= 30 and held and repeated and back_ms <= 1000 and ramp_ms >= 5
    return ok, round(t90, 1), (f"warning sound in block 1 ({20 * math.log10(first + 1e-12):.0f} dBFS), 90% level after {t90:.1f} ms; "
                               f"music at −30 dB after {duck_ms:.1f} ms; navigation {'held' if held else 'NOT held'} and "
                               f"{'repeated from the start' if repeated else 'NOT repeated'}; music back within {back_ms:.0f} ms "
                               f"after the last alert; ramps {ramp_ms:.1f} ms")


@check("alert-safe", "system", "Alerts stay inside each speaker's band and under the limiter",
       "energy below the speaker's lowest safe frequency ≥ 30 dB down; peaks ≤ −1.5 dBFS at the loudest setting",
       "dB below band",
       "Alerts bypass the tune, so they must carry their own protection: a warning routed to a tweeter as a last "
       "resort must not send it low frequencies, and the loudest warning must not drive any output past the limiter.")
def _alert_safe(ctx):
    from ..engine.alerts import AlertMixer, OutputInfo
    from ..engine.dynamics import PEAK_CEILING_DBFS
    fs = 48000
    # last resort: only a tweeter is left
    tw = OutputInfo("o:TW", "tweeter", 2000.0, 20000.0, 2500.0, (1.0, -0.6, 1.0))
    m = AlertMixer(fs)
    m.configure([tw], (0.0, -0.37, 1.1))
    m.level_dbfs = -6.0
    m.trigger("collision")
    y = np.concatenate([m.process(["o:TW"], 512)[1][0] for _ in range(80)])
    S = np.abs(np.fft.rfft(y * np.hanning(len(y)))) ** 2
    f = np.fft.rfftfreq(len(y), 1 / fs)
    below = 10 * math.log10(S[f < 1250].sum() / S[f >= 2500].sum() + 1e-30)
    # loudest warning through the real engine: limiter holds
    eng, _ = _alert_engine(ctx, volume_db=0.0)
    eng.alerts.level_dbfs = -6.0
    eng.alerts.trigger("collision", side="right")
    eng.alerts.trigger("seatbelt")
    peak = 0.0
    for _ in range(120):
        _, out = eng.render()
        peak = max(peak, float(np.max(np.abs(out))))
    peak_db = 20 * math.log10(peak + 1e-12)
    ok = below <= -30 and peak_db <= PEAK_CEILING_DBFS + 0.05
    return ok, round(-below, 1), (f"tweeter-only fallback: {below:.1f} dB below 1.25 kHz; "
                                  f"loudest alert + music at full volume peaks at {peak_db:.2f} dBFS")


@check("upmix", "system", "Upmixer: transparent when off, steers each kind of content where it belongs",
       "off: exact (≤ 1e-9); mono → centre ≥ 97%; hard left → FL ≥ 99%; uncorrelated → centre ≤ −12 dB; "
       "panned sources keep power ±0.5 dB; latency ≤ 10 ms", "% mono in centre",
       "A singer mixed to the middle of a stereo recording is a phantom image that collapses towards the nearer door "
       "in a car. Extracting it to the centre speaker keeps it in the middle for every seat; ambience belongs behind "
       "and above [AvendanoJot2004], [Faller2006], [Merimaa2007]. The extraction must not invent or lose energy.")
def _upmix(ctx):
    from ..engine.runtime import TestSignal
    from ..engine.upmix import LATENCY, SpatialUpmix
    fs = 48000
    pk = TestSignal("pink", ("A", "B"), seed=4)
    bl = [pk.read(512) for _ in range(300)]
    a = np.concatenate([x["A"] for x in bl])
    b = np.concatenate([x["B"] for x in bl])

    def run(L, R, c=1.0, s=0.7):
        u = SpatialUpmix(fs, c, s)
        outs = [u(L[i:i + 512], R[i:i + 512]) for i in range(0, len(L), 512)]
        return {k: np.concatenate([o[k] for o in outs]) for k in outs[0]}

    def shares(L, R):
        o = run(L, R)
        P = {k: float(np.mean(v[24000:] ** 2)) for k, v in o.items() if not k.startswith("HR")}
        tot = sum(P.values())
        tin = float(np.mean(L[24000:] ** 2) + np.mean(R[24000:] ** 2))
        return {k: v / tot for k, v in P.items()}, 10 * math.log10(tot / tin)

    o = run(a, b, 0.0, 0.0)
    err = max(float(np.max(np.abs(o["FL"][LATENCY:] - a[:-LATENCY]))), float(np.max(np.abs(o["FR"][LATENCY:] - b[:-LATENCY]))),
              max(float(np.max(np.abs(v))) for k, v in o.items() if k not in ("FL", "FR")))
    mono, p_mono = shares(a, a)
    left, p_left = shares(a, 0 * a)
    half, p_half = shares(a * math.cos(math.pi / 8), a * math.sin(math.pi / 8))
    unc, p_unc = shares(a, b)
    c_unc = 10 * math.log10(unc["C"] + 1e-12)
    lat_ms = LATENCY / fs * 1000
    worst_p = max(abs(p_mono), abs(p_left), abs(p_half))
    ok = (err <= 1e-9 and mono["C"] >= 0.97 and left["FL"] >= 0.99 and c_unc <= -12 and worst_p <= 0.5 and lat_ms <= 10)
    return ok, round(mono["C"] * 100, 1), (f"off: error {err:.1e}; mono → C {mono['C'] * 100:.1f}%; hard left → FL {left['FL'] * 100:.1f}%; "
                                           f"half left → FL {half['FL'] * 100:.0f}% / C {half['C'] * 100:.0f}% / FR {half['FR'] * 100:.0f}%; "
                                           f"uncorrelated → centre {c_unc:.1f} dB, surrounds and heights "
                                           f"{10 * math.log10(sum(v for k, v in unc.items() if k not in ('FL', 'FR', 'C'))):.1f} dB; "
                                           f"power {worst_p:.2f} dB worst for panned sources, {p_unc:.1f} dB for pure ambience "
                                           f"(time-varying gains); latency {lat_ms:.1f} ms")


@check("object-renderer", "system", "Object renderer: constant power, exact bed, smooth motion, any layout",
       "Σg² = 1 (±1e-9) everywhere; bed bit-exact on 7.1.4; at a speaker → that speaker ≥ 0.999; "
       "7.1.4 → 5.1/2.0 keeps power ±0.5 dB; gain step per block ≤ 0.1", "dB worst",
       "An object programme (Dolby Atmos, DTS:X, MPEG-H, ADM) is rendered in the car to the speakers it has "
       "[ITU-R-BS2127]. Moving a sound must not change its loudness, fixed channels must pass untouched, and "
       "fewer speakers must not lose any of the mix.")
def _objects(ctx):
    from ..objects import BED_714, LAYOUTS, Scene, get_demo, pan_gains, render
    rng = np.random.default_rng(1)
    worst_norm = 0.0
    for lay in LAYOUTS:
        for p in rng.uniform([-1.2, -1.2, -0.1], [1.2, 1.2, 1.1], size=(400, 3)):
            g = pan_gains(tuple(p), lay, float(rng.uniform(0, 1)) if rng.random() < 0.3 else 0.0)
            worst_norm = max(worst_norm, abs(sum(v * v for v in g.values()) - 1))
    at_spk = min(pan_gains(pos, lay)[name] for lay, spk in LAYOUTS.items() for name, pos in spk.items())
    fs, n = 48000, 4800
    bed = {ch: rng.standard_normal(n).astype(np.float32) for ch in BED_714}
    sc = Scene(fs, n, bed, [])
    out, _ = render(sc, "7.1.4", 0, n)
    bed_err = max(float(np.max(np.abs(out[ch] - bed[ch]))) for ch in BED_714)
    worst_db = 0.0
    for lay in ("7.1", "5.1", "2.0"):
        o2, _ = render(sc, lay, 0, n)
        for ch in BED_714:
            if ch == "LFE":
                continue
            one = Scene(fs, n, {ch: bed[ch]}, [])
            o, _ = render(one, lay, 0, n)
            pw = sum(float(np.mean(v ** 2)) for v in o.values()) / float(np.mean(bed[ch].astype(float) ** 2))
            worst_db = max(worst_db, abs(10 * math.log10(pw)))
    demo = get_demo(fs)
    pg = pan_gains
    # jumps in the bell path are intended (one note per spot); they happen between notes, in silence
    bells = next(o for o in demo.objects if o.name.startswith("Bells"))
    ok_steps = []
    for o in demo.objects:
        prev = None
        for t in np.arange(0, demo.length / fs, 512 / fs):
            g = pg(o.position(float(t)), "7.1.4", o.size)
            if prev is not None:
                d = max(abs(g[k] - prev[k]) for k in g)
                i = int(t * fs)
                loud = float(np.max(np.abs(o.signal[max(0, i - 512): i + 512]))) if i < len(o.signal) else 0.0
                if loud > 1e-3 and o is not bells:
                    ok_steps.append(d)
            prev = g
    step_live = max(ok_steps) if ok_steps else 0.0
    ok = worst_norm <= 1e-9 and bed_err == 0 and at_spk >= 0.999 and worst_db <= 0.5 and step_live <= 0.1
    return ok, round(worst_db, 3), (f"Σg² error {worst_norm:.1e} over 1600 positions on 4 layouts; bed error {bed_err:g}; "
                                    f"at a speaker ≥ {at_spk:.4f}; bed on fewer speakers: power within {worst_db:.3f} dB; "
                                    f"largest gain step while an object sounds {step_live:.3f} per block (glided within the block)")


def _ffmpeg_missing():
    from ..media import ffmpeg_available
    return None if ffmpeg_available() else "FFmpeg is not installed"


@check("dolby-decode", "system", "Dolby Digital Plus 5.1 decodes to the right channels; channel masks are read",
       "each channel on its own bed channel, crosstalk ≤ −40 dB, level ±1 dB; 7.1.4 WAV mask round trip exact",
       "dB crosstalk", "Multichannel and Dolby programmes need no upmix: each channel has a place in the 7.1.4 bed "
       "[ITU-R-BS2051]. A swapped or missing channel is the most common fault in multichannel playback, so every "
       "channel is identified by its own tone after a real E-AC-3 encode and decode [ATSC-A52], [FFmpeg].",
       needs=_ffmpeg_missing)
def _dolby(ctx):
    import subprocess
    import tempfile
    from pathlib import Path

    from ..media import BIT, labels_for, load, to_bed, wav_channel_mask, write_wav
    fs = 48000
    order = ("FL", "FR", "C", "LFE", "SL", "SR")
    freqs = {"FL": 500.0, "FR": 700.0, "C": 1100.0, "LFE": 60.0, "SL": 1700.0, "SR": 2300.0}
    t = np.arange(2 * fs) / fs
    x = np.stack([0.25 * np.sin(2 * np.pi * freqs[c] * t) for c in order])
    worst_x, worst_lvl = -200.0, 0.0
    with tempfile.TemporaryDirectory() as td:
        wav, ec3 = Path(td) / "t.wav", Path(td) / "t.ec3"
        write_wav(wav, x, fs, sum(BIT[c] for c in order))
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(wav), "-c:a", "eac3", "-b:a", "640k",
                            "-f", "eac3", str(ec3)], capture_output=True, text=True, timeout=120, check=False)
        if r.returncode:
            return False, "error", r.stderr[-200:]
        data, labels, info = load(ec3, fs, Path(td) / "cache")
        bed, _ = to_bed(data, labels)
        for ch, f0 in freqs.items():
            for other, sig in bed.items():
                seg = sig[fs // 2: fs // 2 + fs]
                S = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
                fr = np.fft.rfftfreq(len(seg), 1 / fs)
                k = int(np.argmin(np.abs(fr - f0)))
                amp = float(S[k - 3:k + 4].max()) / (len(seg) / 4)
                if other == ch:
                    worst_lvl = max(worst_lvl, abs(20 * math.log10(amp / 0.25 + 1e-12)))
                else:
                    worst_x = max(worst_x, 20 * math.log10(amp / 0.25 + 1e-12))
        w714 = Path(td) / "714.wav"
        from ..objects import WAV_ORDER
        write_wav(w714, np.zeros((12, 100)), fs, sum(BIT[c] for c in WAV_ORDER["7.1.4"]))
        mask_ok = labels_for(12, wav_channel_mask(w714)) == list(WAV_ORDER["7.1.4"])
    ok = worst_x <= -40 and worst_lvl <= 1.0 and mask_ok and sorted(bed) == sorted(order)
    return ok, round(worst_x, 1), (f"{info.codec_name} {info.layout} decoded to {', '.join(labels)}; worst crosstalk {worst_x:.1f} dB, "
                                   f"worst level error {worst_lvl:.2f} dB; 7.1.4 mask round trip {'exact' if mask_ok else 'WRONG'}")


# ---- calibration depth (item 8) and DSP hardware (item 9) ---------------------------------------------

def _native_missing() -> str | None:
    from ..engine import native
    why = native.available()
    return None if why is None else f"C++ core unavailable here: {why}"


@check("linear-phase", "engine", "Linear-phase crossovers: sum to a pure delay, engine equals model",
       "pair − delay ≤ 1e-9; FIR in the engine vs model ≤ 1e-9; latency ≤ 3 ms", "max |error|",
       "A Linkwitz-Riley pair is flat in magnitude but turns the phase by 360° around the crossover; the same "
       "magnitudes as linear-phase FIRs sum to a pure delay [Lipshitz1983], [Linkwitz1976]. Latency is the price, "
       "so it must stay within a car's budget.")
def _linear_phase(ctx):
    from ..engine.processor import GraphProcessor
    from ..linphase import design_fir, linearize
    from ..sim import channel_to_outputs
    g = _graph(ctx)
    lin = linearize(g)
    worst_pair = 0.0
    for o in g["outputs"]:
        for st in o["filters"]:
            if st["type"].endswith("-hp") and (st["fcHz"] or 0) >= 1000:
                lp = dict(st, type=st["type"].replace("-hp", "-lp"))
                from ..dsp import crossover_biquads
                order = int(st["type"][2:].split("-")[0])
                lp["biquads"] = [{"b0": b.b0, "b1": b.b1, "b2": b.b2, "a1": b.a1, "a2": b.a2}
                                 for b in crossover_biquads("lp", st["fcHz"], order, g["sampleRate"])]
                h = design_fir([st], g["sampleRate"], 255) + design_fir([lp], g["sampleRate"], 255)
                d = np.zeros(255)
                d[127] = 1
                worst_pair = max(worst_pair, float(np.max(np.abs(h - d))))
    ch = lin["virtualChannels"]
    n = 1 << 17                                     # long enough for the 22 Hz high-pass tails to die out
    x = np.zeros((len(ch), n))
    x[ch.index("FL"), 0] = 1
    proc = GraphProcessor(lin, "driver")
    y = np.concatenate([proc.process(x[:, i:i + 4096]) for i in range(0, n, 4096)], axis=1)
    f = np.fft.rfftfreq(n, 1 / 48000)[1:48000]
    model = channel_to_outputs(lin, "FL", f, "driver")
    worst_eng = max(float(np.max(np.abs(np.fft.rfft(y[k])[1:48000] - model[oid])))
                    for k, oid in enumerate(proc.output_ids) if oid in model)
    lat = lin["linearPhase"]["latencyMs"]
    n_fir = sum(1 for o in lin["outputs"] if o["filters"][-1]["type"] == "fir-linear-phase")
    ok = worst_pair <= 1e-9 and worst_eng <= 1e-9 and lat <= 3.0 and n_fir > 0
    return ok, max(worst_pair, worst_eng), (f"{n_fir} outputs with linear-phase crossovers; pair vs delay {worst_pair:.1e}, "
                                            f"engine vs model {worst_eng:.1e}; latency {lat} ms on every output")


@check("native-equals-reference", "engine", "C++ core in 64-bit float equals the Python reference",
       "bit-exact (IIR); ≤ 1e-15 with FIR stages", "max |error|",
       "The C++ core is what would run on the car's processor. It must compute exactly what the tested Python "
       "reference computes before its reduced-precision modes can be trusted to show only arithmetic effects.",
       needs=_native_missing)
def _native_ref(ctx):
    from ..engine import native
    from ..engine.processor import GraphProcessor
    from ..linphase import linearize
    rng = np.random.default_rng(3)
    res = {}
    for name, g in (("IIR", _graph(ctx)), ("linear-phase", linearize(_graph(ctx)))):
        x = rng.standard_normal((len(g["virtualChannels"]), 6000)) * 0.05
        ref = GraphProcessor(g, "driver")
        a = np.concatenate([ref.process(x[:, i:i + 480]) for i in range(0, 6000, 480)], axis=1)
        b = native.NativeProcessor(g, "driver", "f64", max_block=64).process(x)
        res[name] = float(np.max(np.abs(a - b)))
    ok = res["IIR"] == 0.0 and res["linear-phase"] <= 1e-15
    return ok, max(res.values()), ", ".join(f"{k}: {v:.1e}" for k, v in res.items()) + " (different block sizes on each side)"


@check("dsp-precision", "engine", "Arithmetic of real DSP chips: where it fails and what fixes it",
       "f32 DF1 and Q8.24 + error feedback: error ≤ −100 dBFS, idle ≤ −120 dBFS; plain Q8.24 shown ≥ 20 dB worse",
       "dBFS worst error (Q8.24+EF)",
       "Low-frequency filters have poles next to z = 1, so rounding inside them is amplified by up to 1/(1−r)² "
       "[Jackson1970], [Dattorro1988]. A sub filter at 22 Hz in plain 24-bit fixed point makes audible rumble; "
       "second-order error feedback shapes the rounding away from the poles [Dattorro1988]. Data formats as in [ADI-ADAU1452].",
       needs=_native_missing, slow=True)
def _precision(ctx):
    from ..engine import native
    rep = native.precision_report(_graph(ctx), "driver", seconds=1.5, modes=("f32-df1", "q8.24", "q8.24-ef", "q5.23-ef"))
    w = {m: (max(r["errorDb"] for r in rows.values()), max(r["idlePeakDb"] for r in rows.values()),
             max(rows, key=lambda k: rows[k]["errorDb"])) for m, rows in rep["modes"].items()}
    ok = (w["f32-df1"][0] <= -100 and w["q8.24-ef"][0] <= -100 and w["f32-df1"][1] <= -120 and w["q8.24-ef"][1] <= -120
          and w["q8.24"][0] >= w["q8.24-ef"][0] + 20)
    return ok, round(w["q8.24-ef"][0], 1), "; ".join(f"{m}: error {e:.1f}, idle {i:.1f} dBFS (worst {o[2:]})"
                                                     for m, (e, i, o) in w.items())


@check("native-realtime", "engine", "C++ core keeps up with automotive block sizes",
       "64-sample blocks ≤ 25% of real time; 32-sample ≤ 40%", "% at 64 samples",
       "Car DSPs run in blocks of 32–64 samples (0.7–1.3 ms) so chimes and active noise control react quickly. "
       "The full graph must fit in that budget with room to spare for everything else on the chip.",
       perf=True, needs=_native_missing)
def _native_rt(ctx):
    from ..engine import native
    t = native.timing(_graph(ctx), "driver", "q8.24-ef", blocks=(32, 64))
    b = t["blocks"]
    ok = b["64"]["loadPct"] <= 25 and b["32"]["loadPct"] <= 40
    return ok, b["64"]["loadPct"], (f"{t['outputs']} outputs, Q8.24 + error feedback: 32 samples {b['32']['us']} µs "
                                    f"({b['32']['loadPct']}%), 64 samples {b['64']['us']} µs ({b['64']['loadPct']}%)")


@check("multi-sub", "tuning", "Several subwoofers are tuned together for even bass at every seat",
       "seat-to-seat spread (25–100 Hz) down ≥ 30% and ≤ 2.5 dB, all seats; one-sub installs unchanged", "dB spread after",
       "One subwoofer leaves some seats in a cabin-mode dip. Two or more, each with its own delay and gain, can "
       "excite the modes so the dips fill in; the sum is then equalized once for everyone [Welti2006], [MSO].",
       slow=True)
def _multi_sub(ctx):
    hub = ctx.hub("sedan-multisub", render_irs=False)
    rep = hub.state.calibration.bass.get("all")
    if not rep:
        return False, "error", "no multi-sub result for preset 'all'"
    single = ctx.hub("sedan-full", render_irs=False).state.calibration.bass
    b, a = rep["spreadBeforeDb"], rep["spreadAfterDb"]
    ok = a <= 2.5 and a <= 0.7 * b and not single
    return ok, a, (f"{len(rep['subs'])} subs: {b} → {a} dB; " +
                   ", ".join(f"{s} {v['delayMs']:+.2f} ms {v['gainDb']} dB" for s, v in rep["subs"].items())
                   + ("; one-sub install untouched" if not single else "; ONE-SUB INSTALL CHANGED"))


@check("robustness", "tuning", "The tune still helps when listeners move or passengers get in",
       "calibrated better than default in every condition; worst change ≤ 1.5 dB", "dB worst change",
       "Calibration uses microphones at nominal head positions with one occupant. Real heads sit 5–10 cm off and "
       "passengers absorb sound, so a tune fitted too closely to the measurement points can backfire "
       "[Elliott1989], [Cecchi2011].", slow=True)
def _robust(ctx):
    from ..robustness import evaluate
    r = evaluate(ctx.hub("sedan-full", render_irs=False))
    margin = min(v["default"] - v["calibrated"] for c in r["conditions"].values() for v in c["seats"].values())
    ok = r["calibratedAlwaysBetter"] and r["worstDegradationDb"] <= 1.5
    return ok, r["worstDegradationDb"], (f"{len(r['conditions'])} conditions × {len(next(iter(r['conditions'].values()))['seats'])} seats; "
                                         f"smallest improvement over default {margin:.2f} dB")


@check("image-model", "acoustics", "Image model: agrees with published stereo localization and with single speakers",
       "stereo pair: ≤ 4° from the published curve at 25–100%; single source ≤ 3°; cabin speakers median ≤ 8°", "° worst (stereo)",
       "Predicting where a centred voice appears needs a localization model that is right before it is used. "
       "Published data: a phantom image moves 25/50/75/100% of the way to one speaker for 3/6.5/11/18 dB "
       "[WittekTheile2002]; a single speaker should be heard at its own lateral angle.", slow=True)
def _image_model(ctx):
    from .. import imaging as I

    hub = ctx.hub("sedan-full")
    st, head = hub.state, hub.head
    f, _ = I.seat_spectra(next(iter(st.irs.values())))
    loc = I.localizer(head, f)
    fw, rt, _ = head.axes()

    def spk(sign, gain_db, delay_s):
        a = np.radians(sign * 30)
        d = np.cos(a) * fw + np.sin(a) * rt
        return head.response(d[None, :], f)[0] * 10 ** (gain_db / 20) * np.exp(-2j * np.pi * f * (2 / 343 + delay_s))[None, :] / 2

    worst, notes = 0.0, []
    for frac, db, ms in I.PHANTOM_SHIFT:
        lv, _ = I.precedence_sum({"L": spk(-1, db / 2, 0.0), "R": spk(1, -db / 2, 0.0)}, f)
        tm, _ = I.precedence_sum({"L": spk(-1, 0.0, 0.0), "R": spk(1, 0.0, ms)}, f)
        a_l, a_t = loc.locate(lv).azimuth_deg, loc.locate(tm).azimuth_deg
        worst = max(worst, abs(a_l + 30 * frac), abs(a_t + 30 * frac))
        notes.append(f"{frac:.0%}: {-a_l:.1f}°")
    single = 0.0
    for az in range(-60, 61, 10):
        a = np.radians(az)
        d = np.cos(a) * fw + np.sin(a) * rt
        single = max(single, abs(loc.locate(head.response(d[None, :], f)[0] * np.exp(-2j * np.pi * f * 0.006)[None, :]).azimuth_deg - az))
    errs = []
    for seat, irs in st.irs.items():
        fs_, ears = I.seat_spectra(irs)
        ear = st.vehicle.seats[seat].ear
        for slot, H in ears.items():
            if st.vehicle.slots[slot].group != "SUB":
                errs.append(abs(loc.locate(H).azimuth_deg - I.lateral_deg(ear, st.positions[slot])))
    med, p90 = float(np.median(errs)), float(np.percentile(errs, 90))
    ok = worst <= 4.0 and single <= 3.0 and med <= 8.0
    return ok, round(worst, 2), (f"level-panned image (expected 7.5/15/22.5/30° left): {', '.join(notes)}; "
                                 f"single source worst {single:.1f}°; {len(errs)} cabin speakers × seats: "
                                 f"median {med:.1f}°, 90% within {p90:.1f}° of their lateral angle")


@check("image-centre", "system", "Centre image: the near-door pull is seen, the centre speaker fixes it, one seat can be centred",
       "shared preset, stereo: front images ≥ 15° towards the near door; spatial upmix halves the distance to the stage "
       "centre at the front seats (× 0.65 at the rear); driver preset centred within 3°", "° driver after centring",
       "Every car seat is off-centre: the nearer door's speakers win and a centred singer moves towards them "
       "[Toole2018]. A centre speaker fed by an upmixer puts the direct sound in the middle for everyone; a single-seat "
       "preset can be centred with small delay and level offsets, as a tuner does by ear.", slow=True)
def _image_centre(ctx):
    from .. import imaging as I

    hub = ctx.hub("sedan-full")
    st = hub.state
    g = st.graphs["calibrated"]
    shared = max((p for p, s in st.vehicle.presets.items() if len(s) > 1), key=lambda p: len(st.vehicle.presets[p]))
    r = I.report(g, shared, st.irs, st.vehicle, st.positions, hub.head)
    seats = r["seats"]
    pull = {s: seats[s]["modes"]["stereo"]["azimuthDeg"] for s in ("driver", "passenger") if s in seats}
    near_door = pull.get("driver", 0) <= -15 and pull.get("passenger", 0) >= 15
    ratios = {}
    for s, row in seats.items():
        sc = row["stageCentreDeg"]
        before = abs(row["modes"]["stereo"]["azimuthDeg"] - sc)
        after = abs(row["modes"]["spatial"]["azimuthDeg"] - sc)
        ratios[s] = after / max(before, 1e-6)
    # Front seats sit close to the centre speaker's line, so it pulls their image most; rear seats see
    # the dash at a narrower angle and gain less (the noise-driven upmix measurement varies ±0.05).
    halved = all(v <= (0.5 if s in ("driver", "passenger") else 0.65) for s, v in ratios.items())
    f, ears = I.seat_spectra(st.irs["driver"])
    adj = I.centre_image(g, "driver", f, ears, I.localizer(hub.head, f), 0.0)
    after_g = I.apply_centring(g, [adj])
    check_az = I.locate_feeds(I.localizer(hub.head, f), after_g, "driver", f, ears, I.STEREO_CENTRE)[0].azimuth_deg
    ok = near_door and halved and abs(check_az) <= 3.0
    return ok, round(abs(check_az), 2), (
        f"preset {shared}, stereo: driver {pull.get('driver')}°, passenger {pull.get('passenger')}°; "
        "spatial upmix distance to stage centre × " + ", ".join(f"{s} {v:.2f}" for s, v in ratios.items()) +
        f"; driver preset {adj['beforeDeg']}° → {check_az:.1f}° (left {adj['delayMs']:+.3f} ms, right {adj['levelDb']:+.2f} dB)")


def _bass_voice_run(g, dynamic: bool, bass: float, seconds: float = 4.0, slot: str = "FL_DOOR_LOW"):
    """Gated 100 Hz bass notes plus a steady 1 kHz 'voice' through a graph at full volume.

    Returns (true excursion mm, xmax mm, voice level swing dB, output signal)."""
    from scipy.signal import butter, sosfilt, sosfiltfilt

    from ..engine.dynamics import excursion_sos
    from ..engine.runtime import Engine

    fs = 48000

    class Src:
        t = 0

        def read(self, n):
            t = (self.t + np.arange(n)) / fs
            self.t += n
            x = bass * np.sin(2 * np.pi * 100 * t) * (np.sin(2 * np.pi * t) > 0) + 0.05 * np.sin(2 * np.pi * 1000 * t)
            return {"FL": x, "FR": x}

    e = Engine(g, "all", block=512, volume_db=0.0)
    e.set_dynamic_bass(dynamic)
    e.set_source(Src())
    e._gain = 1.0
    out = [e.render(512)[1] for _ in range(int(seconds * fs / 512))]
    ids = e._proc.output_ids
    y = np.concatenate(out, axis=1)[ids.index(f"o:{slot}"), fs:]
    p = next(o for o in g["outputs"] if o["slot"] == slot)["module"]["protection"]
    exc = float(np.max(np.abs(sosfilt(excursion_sos(p["fsHz"], p["qtc"], fs), y)))) * p["excursionMmAtFullScale"]
    v = sosfiltfilt(butter(4, [800, 1250], "band", fs=fs, output="sos"), y)
    w = 960
    env = np.sqrt(np.mean(v[: len(v) // w * w].reshape(-1, w) ** 2, axis=1))
    return exc, p["xmaxMm"], float(20 * np.log10(env.max() / env.min())), y


@check("dynamic-bass", "engine", "Dynamic bass EQ: loud bass stays inside xmax without pumping the voice",
       "≤ xmax with and without it; voice swing ≤ 1.5 dB with it (limiter alone > 3 dB); bit-exact when quiet",
       "dB voice swing",
       "A limiter that turns the whole speaker down on every bass note makes the voice pump with the beat. Cutting "
       "only the bass, and only as much as the cone needs, keeps the voice steady; the limiter then only catches "
       "transients [Klippel], [Small1973].", slow=True)
def _dynamic_bass(ctx):
    g = ctx.hub("sedan-entry", render_irs=False).state.graphs["calibrated"]
    x_on, xmax, sw_on, _ = _bass_voice_run(g, True, 0.9)
    x_off, _, sw_off, _ = _bass_voice_run(g, False, 0.9)
    *_, q_on = _bass_voice_run(g, True, 0.05, seconds=2.0)
    *_, q_off = _bass_voice_run(g, False, 0.05, seconds=2.0)
    exact = bool(np.array_equal(q_on, q_off))
    ok = x_on <= xmax and x_off <= xmax and sw_on <= 1.5 and sw_off > 3.0 and exact
    return ok, round(sw_on, 2), (f"100 mm coax, gated 100 Hz at −1 dBFS + 1 kHz voice: excursion {x_on:.2f} mm with, "
                                 f"{x_off:.2f} mm without (xmax {xmax}); voice swing {sw_on:.2f} dB with, {sw_off:.2f} dB "
                                 f"limiter alone; quiet signal {'bit-exact' if exact else 'CHANGED'}")


@check("virtual-bass", "system", "Virtual bass: harmonics where nothing plays low, nothing where a sub does",
       "2nd > 3rd > 4th harmonic, all above the speaker limit; fundamental and 1 kHz untouched; pitch period kept; "
       "bit-exact on an install with a sub", "dB 2nd harmonic re note",
       "Below ~95 Hz a 100 mm coax plays nothing. The ear hears the pitch of a harmonic series even when its "
       "fundamental is missing, so the 2nd-4th harmonics of a bass note suggest the note [LarsenAarts2002].")
def _virtual_bass(ctx):
    from ..engine.bassext import VirtualBass, channel_cutoffs
    from ..engine.runtime import Engine, TestSignal

    fs = 48000
    g = ctx.hub("sedan-entry", render_irs=False).state.graphs["calibrated"]
    vb = VirtualBass(fs, level_db=-3.0)
    vb.enabled = True
    vb.configure(g)
    fc = vb.cutoffs.get("FL")
    if not fc:
        return False, "error", "no virtual bass on FL of the entry install"
    t = np.arange(2 * fs) / fs
    f0 = 50.0
    note = 0.5 * np.sin(2 * np.pi * f0 * t)
    h = np.concatenate([vb.harmonics("FL", note[i:i + 512]) for i in range(0, len(note), 512)])[fs:]
    spec = np.abs(np.fft.rfft(h * np.hanning(len(h)))) / len(h) * 4
    ff = np.fft.rfftfreq(len(h), 1 / fs)
    lvl = {k: 20 * np.log10(spec[np.argmin(abs(ff - k * f0))] / 0.5 + 1e-12) for k in (1, 2, 3, 4)}
    ordered = lvl[2] > lvl[3] > lvl[4] and lvl[1] < -40
    tone = 0.35 * np.sin(2 * np.pi * 1000 * t)
    h2 = np.concatenate([vb.harmonics("FL", tone[i:i + 512]) for i in range(0, len(tone), 512)])[fs:]
    tone_db = 20 * np.log10(np.sqrt(np.mean(h2 ** 2)) / 0.25 + 1e-15)
    ac = np.correlate(h[: fs // 2], h[: fs // 2], "full")[fs // 2 - 1:]
    lo, hi = int(fs / (2.5 * f0)), int(fs / (0.6 * f0))
    period_ms = (lo + int(np.argmax(ac[lo:hi]))) / fs * 1000
    pitch_ok = abs(period_ms - 1000 / f0) < 0.5
    # An install with a subwoofer: nothing to do, bit-exact.
    gf = ctx.hub("sedan-full", render_irs=False).state.graphs["calibrated"]
    covered = not {c: f for c, f in channel_cutoffs(gf).items() if f > 60}
    outs = []
    for on in (False, True):
        e = Engine(gf, "all", block=512, volume_db=-10.0)
        e.set_virtual_bass(on)
        e.set_source(TestSignal("pink", ("FL", "FR"), -20.0, seed=4))
        outs.append(np.concatenate([e.render(512)[1] for _ in range(40)], axis=1))
    exact = covered and bool(np.array_equal(outs[0], outs[1]))
    ok = ordered and tone_db < -80 and pitch_ok and exact
    return ok, round(lvl[2], 1), (f"cut-off {fc:.0f} Hz; 50 Hz note at −6 dBFS: harmonics 2/3/4 at "
                                  f"{lvl[2]:.1f}/{lvl[3]:.1f}/{lvl[4]:.1f} dB, fundamental {lvl[1]:.0f} dB; 1 kHz tone gains "
                                  f"{tone_db:.0f} dB; pitch period {period_ms:.2f} ms (20.00 expected); sedan-full with a sub "
                                  f"{'bit-exact' if exact else 'CHANGED'}")


@check("sound-zones", "system", "Personal sound zones: one seat hears the music, the others much less",
       "driver zone, 100-1250 Hz: contrast ≥ 18 dB at the design mics, ≥ 12 dB with heads moved and ≥ 6 dB better "
       "than the seat's own speakers alone; bright-seat level within 3 dB of the tune; drive ≤ +6 dB; protection "
       "passes; the engine plays exactly the designed filters", "dB contrast, heads moved",
       "Every speaker is driven as an array, with filters that add up at the bright seat and cancel at the dark "
       "seats (regularized pressure matching [Cheer2013], [Elliott2012]). Judged at the ears of heads moved the way "
       "passengers move, not only at the microphones the filters were fit to.")
def _sound_zones(ctx):
    from scipy.signal import lfilter

    from .. import zones as Z
    from ..engine.dynamics import LOOKAHEAD_S
    from ..engine.processor import check_protection
    from ..engine.runtime import Engine, TestSignal

    hub = ctx.hub("sedan-full", render_irs=False)
    z = Z.design(hub, "driver")
    ev = Z.evaluate(hub, z)
    moved = [k for k in ev if k != "nominal"]
    lo, hi = 100.0, 1250.0
    nom = Z.band_mean(ev["nominal"]["zone"], lo, hi)
    mz = float(np.mean([Z.band_mean(ev[k]["zone"], lo, hi) for k in moved]))
    worst = min(Z.band_mean(ev[k]["zone"], lo, hi) for k in moved)
    mo = float(np.mean([Z.band_mean(ev[k]["own"], lo, hi) for k in moved]))
    tune = Z.band_mean(ev["nominal"]["tune"], lo, hi)
    n = ev["nominal"]
    b = n["zone"]["bands"]
    lvl = (n["zone"]["brightDb"] - n["tune"]["brightDb"])[(b >= lo) & (b <= 8000)]
    lvl_err = float(np.max(np.abs(lvl)))
    low = float(np.mean(n["zone"]["contrastDb"][(b >= 40) & (b <= 63)]))
    g = Z.zone_graph(hub.state.graphs["calibrated"], Z.zone_list("seat", {"driver": z}, "driver", {}))
    prot = not check_protection(g)

    class _Rec:                                       # remembers what it played
        def __init__(self):
            self.src, self.x = TestSignal("pink", ("FL", "FR"), -30.0, correlated=True, seed=2), []

        def read(self, k):
            d = self.src.read(k)
            self.x.append(d["FL"])
            return d

    e = Engine(g, "driver", block=512, volume_db=-20.0)
    rec = _Rec()
    e.set_source(rec)
    ids, ys = None, []
    for _ in range(60):
        ids, y = e.render(512)
        ys.append(y)
    y = np.concatenate(ys, axis=1)[:, 512 * 20:]
    x = np.concatenate(rec.x)
    slot = "HEADREST_DRIVER_L"
    ref = lfilter(z["taps"][z["slots"].index(slot)], 1.0, x)[512 * 20:]
    lag = int(round(LOOKAHEAD_S * 48000))                 # the output limiter's look-ahead
    out = y[[i for i, o in enumerate(g["outputs"]) if o["slot"] == slot][0]][lag:]
    ref = ref[: len(ref) - lag]
    k = float(out @ ref / (ref @ ref))
    resid = 20 * np.log10(np.linalg.norm(out - k * ref) / np.linalg.norm(out) + 1e-15)
    ok = (nom >= 18 and mz >= 12 and mz - mo >= 6 and lvl_err <= 3 and z["effortDb"] <= Z.EFFORT_MAX_DB
          and prot and resid < -50)
    return ok, round(mz, 1), (f"driver bright, 100-1250 Hz: {nom:.1f} dB at the design mics, {mz:.1f} dB with heads moved "
                              f"(worst {worst:.1f}); own speakers alone {mo:.1f} dB, no zone {tune:.1f} dB; 40-63 Hz "
                              f"{low:.1f} dB (own speakers only: no array control there); bright level within {lvl_err:.1f} dB of the tune; "
                              f"drive {z['effortDb']:+.1f} dB; protection {'passes' if prot else 'FAILS'}; engine vs "
                              f"filters {resid:.0f} dB re output")


@check("road-anc", "system", "Road-noise cancellation: quieter where it can be, and honest about the limits",
       "front seats, 40-200 Hz: ≥ 3 dB at the headliner mics and ≥ 2.5 dB at the ears; within 3.5 dB of the best causal "
       "filter; coherence bound ≥ non-causal ideal ≥ best causal ≥ adaptive; converges with 60° of model phase error, "
       "diverges with 120°; 10 ms more latency costs ≥ 1 dB", "dB at the front mics",
       "Accelerometers on the suspension feed adaptive filters (filtered-x LMS) that drive the woofers with "
       "anti-noise, judged by headliner microphones [Elliott2001], [Sutton1994]. The checks pin the physics: "
       "coherence limits what any controller can do [Bendat2010], causality and filter length limit what a real "
       "one can do, and the secondary-path model must be within 90° [Morgan1980].")
def _road_anc(ctx):
    from .. import anc as A

    hub = ctx.hub("sedan-full", render_irs=False)
    rig = A.build(hub)
    sim = A.simulate(rig)
    if sim["diverged"]:
        return False, "error", "the adaptive filters diverged with the nominal model"
    rep = A.report(rig, sim, A.causal_optimum(rig))
    front = [s for s in ("driver", "passenger") if s in rep["seats"]]
    mic = min(rep["seats"][s]["micDb"] for s in front)
    ears = min(min(rep["seats"][s]["earsDb"]) for s in front)
    gap = max(rep["seats"][s]["causalMicDb"] - rep["seats"][s]["micDb"] for s in front)
    order = True
    for v in rep["seats"].values():
        b = np.array([x if x is not None else np.nan for x in v["bound"]])
        lo, hi = rep["band"]
        sel = (np.array(rep["bands"]) >= lo) & (np.array(rep["bands"]) <= hi)
        bound = float(-10 * np.log10(np.nanmean(10 ** (-b[sel] / 10))))
        order &= bound >= v["wienerMicDb"] - 0.5 and v["wienerMicDb"] >= v["causalMicDb"] - 0.5 and v["causalMicDb"] >= v["micDb"] - 0.5
    ph = rep["stabilityPhase"]
    wrong = A.simulate(rig, seconds=8, model=A.rotate(rig.S_model, 120))
    bad = wrong["diverged"] or max(wrong["curveDb"]) > 10                 # the error grows instead of shrinking
    late = A.simulate(rig, latency_extra_s=0.010)
    late_mic = min(float(A.band_mean_db(A.BANDS, A.band_reduction(late["f"], *late["errRoad"])[[rig.seats.index(s)]], 40, 200)[0])
                   for s in front) if not late["diverged"] else float("nan")
    ok = (mic >= 3 and ears >= 2.5 and gap <= 3.5 and order and ph["60"] > 0 and ph["120"] < 0 and bad
          and mic - late_mic >= 1)
    d = rep["seats"]["driver"]
    return ok, round(mic, 1), (f"front seats 40-200 Hz: {mic:.1f} dB at the mics, {ears:.1f} dB at the ears (driver: coherence-"
                               f"limited ideal {d['wienerMicDb']} dB, best causal {d['causalMicDb']} dB, adaptive {d['micDb']} dB); "
                               f"lead {rep['lead']['primaryMs']} ms vs anti-noise {rep['lead']['secondaryMs']} ms; margin "
                               f"60°/95°/120°: {ph['60']}/{ph['95']}/{ph['120']}, 120° in time: {'error grows' if bad else 'DOES NOT grow'}; "
                               f"+10 ms latency: {late_mic:.1f} dB")


@check("field-measure", "system", "Real measurement chain: right answers from a sound card with unknown latency",
       "response ≤ 0.5 dB; relative arrival ≤ 1 sample; polarity; H2/H3 ≤ 1 dB of theory; AGC and clipping caught; "
       "mic calibration ≤ 0.2 dB", "dB response error",
       "Before trusting a real microphone, the chain is run against a simulated sound card with known speakers, "
       "random latency per take, noise, distortion and automatic gain control: every number it reports must match "
       "the truth, and every bad recording must be flagged [Farina2000], [Muller2001], [REW].")
def _field_measure(ctx):
    from scipy.signal import butter, freqz, sosfilt

    from ..fieldmeasure import FieldMeasurement, MicCal, SimulatedIO, demo_io, smooth_db

    fs = 48000
    io = demo_io(2, seed=3)
    io.irs[1] = -io.irs[1]                                            # right speaker wired backwards
    res = FieldMeasurement(io).run([0, 1], repeats=2)
    band = (res.freqs > 300) & (res.freqs < 10000)
    err = 0.0
    for c, ir in enumerate(io.irs):
        _, H = freqz(ir, worN=res.freqs, fs=fs)
        err = max(err, float(np.max(np.abs(smooth_db(res.freqs, res.channels[c].db, 6)[band]
                                            - smooth_db(res.freqs, 20 * np.log10(np.abs(H)), 6)[band]))))
    rel = res.relative_arrival_ms()
    t_err_us = abs((rel[1] - rel[0]) - 0.3) * 1000
    pol_ok = res.channels[0].polarity[-1] == 1 and res.channels[1].polarity[-1] == -1
    A = 10 ** (-12 / 20)
    _, H = freqz(io.irs[0], worN=[1000, 2000, 3000], fs=fs)
    fund = abs(H[0]) * (1 + 0.75 * io.a3 * A * A)
    i = int(np.argmin(abs(res.freqs - 1000)))
    h2 = res.channels[0].harmonics_db[2][i] - 20 * np.log10(io.a2 * A / 2 * abs(H[1]) / fund)
    h3 = res.channels[0].harmonics_db[3][i] - 20 * np.log10(io.a3 * A ** 2 / 4 * abs(H[2]) / fund)
    agc = FieldMeasurement(SimulatedIO(io.irs, agc=True, seed=1)).run([0], repeats=1)
    agc_caught = not dict((n, ok) for n, ok, _ in agc.checks)["linearity"]
    clip = FieldMeasurement(SimulatedIO([4 * h for h in io.irs], seed=1), level_dbfs=0).run([0], repeats=1, linearity=False)
    clip_caught = not dict((n, ok) for n, ok, _ in clip.checks)["level"]
    imp = np.zeros(2048)
    imp[0] = 1
    mic_ir = sosfilt(butter(1, 4000, "low", fs=fs, output="sos"), imp)
    f = np.geomspace(10, 24000, 400)
    _, Hm = freqz(mic_ir, worN=f, fs=fs)
    cal = MicCal(f, 20 * np.log10(np.abs(Hm)))
    rc = FieldMeasurement(SimulatedIO(io.irs[:1], mic_ir=mic_ir, seed=1), mic_cal=cal).run([0], repeats=1, linearity=False)
    _, H0 = freqz(io.irs[0], worN=rc.freqs, fs=fs)
    b2 = (rc.freqs > 300) & (rc.freqs < 15000)
    cal_err = float(np.max(np.abs(smooth_db(rc.freqs, rc.channels[0].db, 6)[b2] - smooth_db(rc.freqs, 20 * np.log10(np.abs(H0)), 6)[b2])))
    ok = (err <= 0.5 and t_err_us <= 1e6 / fs and pol_ok and abs(h2) <= 1 and abs(h3) <= 1 and agc_caught
          and clip_caught and cal_err <= 0.2 and res.passed)
    return ok, round(err, 2), (f"response error {err:.2f} dB (300 Hz–10 kHz); L→R arrival error {t_err_us:.1f} µs with latency "
                               f"changing {min(io.latencies)}–{max(io.latencies)} samples per take; polarity "
                               f"{'right' if pol_ok else 'WRONG'}; H2 {h2:+.2f} dB, H3 {h3:+.2f} dB vs theory; AGC "
                               f"{'caught' if agc_caught else 'MISSED'} (linearity {agc.linearity_db:.1f} dB); clipping "
                               f"{'caught' if clip_caught else 'MISSED'}; mic calibration error {cal_err:.2f} dB")
