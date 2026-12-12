"""Calibration solver: from microphone measurements to a measured cabin tune.

Steps (architecture doc section 6; sources in docs/references.md):
1. Installation checks: signal present (SNR), polarity (sign of the direct-sound
   cross-correlation), slot verification (measured arrival times vs. the geometry of every
   slot). A reversed module is compensated in software; a module in the wrong slot blocks the
   tune, because its role, delays and crossovers would all be wrong.
2. Cabin EQ per output: spatially averaged, variably smoothed response vs. the target curve
   inside the output's own pass band; cut-biased parametric fit (eqfit.py).
3. Levels and delays per preset: in-band level matching (attenuate only) and time alignment
   from measured arrival times. Headrest outputs use only their own seat's microphones.
3b. Several subwoofers: optimized together, not each on its own. Per sub: delay, gain and
   polarity, chosen to make the bass the same at every seat (smallest seat-to-seat spread,
   25-100 Hz) without losing output; then one shared EQ for their sum [Welti2006], [MSO].
   Different positions excite the cabin modes differently, so the right combination fills
   the dips one sub alone leaves at some seats.
4. Subwoofer alignment: delay and polarity search that maximizes the summed bass of the
   front pair and the sub(s) across the preset's seats (multi-seat bass optimization in the
   spirit of [MSO], [Welti2006]).
5. Crossover fine alignment: small delay search on the upper tiers of each multi-way group
   to maximize the acoustic sum around each crossover at the preset's seats.
6. Verification: predicted response at every seat before (safe default) and after.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .cabin import SPEED_OF_SOUND_M_S
from .eqfit import FitLimits, Peq, db, fit_peq, peq_db, smooth_power
from .graph import build_graph
from .issues import Issue
from .measure import MeasurementSet
from .sim import channel_to_outputs, predict_at_mics
from .topology import SUB_GROUP, OutputPlan, Topology
from .tune import OutputTune, Tune, safe_default_tune
from .vehicle import VehicleProfile, distance


@dataclass(frozen=True)
class TargetCurve:
    """In-cabin target: bass shelf plus a gentle treble tilt, relative to the midrange.

    Defaults are a moderate starting point below published preference data (in-car listeners
    set on average about +13 dB bass and -2 dB treble vs. flat, with large individual
    differences [Dennis2015]; in-room loudspeaker preferences also vary widely with taste and
    listener training [Olive2013]). Set by listening tests, adjusted by the user.
    """

    bass_db: float = 8.0
    bass_hz: float = 90.0
    tilt_db_per_oct: float = -0.75
    tilt_start_hz: float = 1000.0

    def db(self, f: np.ndarray) -> np.ndarray:
        f = np.asarray(f, dtype=float)
        bass = self.bass_db / (1 + (f / self.bass_hz) ** 2)
        tilt = self.tilt_db_per_oct * np.log2(np.maximum(f, self.tilt_start_hz) / self.tilt_start_hz)
        return bass + tilt


@dataclass(frozen=True)
class CalibrationConfig:
    target: TargetCurve = field(default_factory=TargetCurve)
    seat_weights: dict[str, float] | None = None       # default: front row 1.0, rear row 0.5
    limits: FitLimits = field(default_factory=FitLimits)
    sub_search_ms: tuple[float, float] = (-10.0, 15.0)
    sub_step_ms: float = 0.05
    sub_band_hz: tuple[float, float] = (35.0, 150.0)
    xo_search_ms: float = 0.25
    xo_min_gain_db: float = 0.2
    slot_tolerance_ms: float = 0.25
    min_snr_db: float = 20.0
    metric_band_hz: tuple[float, float] = (40.0, 12000.0)
    multi_sub: bool = True                     # optimize several subwoofers together
    multi_sub_band_hz: tuple[float, float] = (25.0, 100.0)
    multi_sub_delay_ms: float = 6.0            # each extra sub: delay search ± this, relative to the first
    multi_sub_step_ms: float = 0.25
    multi_sub_gains_db: tuple[float, ...] = (-6.0, -4.5, -3.0, -1.5, 0.0)
    multi_sub_level_weight: float = 0.3        # dB of spread traded per dB of output lost


@dataclass(frozen=True)
class OutputCheck:
    slot: str
    snr_db: float
    arrival_error_ms: float | None
    best_slot: str | None
    polarity: int
    status: str  # ok | reversed | dead | wrong-slot | arrival-mismatch


@dataclass
class CalibrationResult:
    ok: bool
    tune: Tune | None
    checks: list[OutputCheck]
    issues: list[Issue]
    metrics: dict[tuple[str, str], dict[str, float]] = field(default_factory=dict)
    curves: dict[str, Any] = field(default_factory=dict)
    bass: dict[str, dict[str, Any]] = field(default_factory=dict)   # multi-sub result per preset


# ---- helpers -----------------------------------------------------------------------------

def _seat_weights(vehicle: VehicleProfile, cfg: CalibrationConfig) -> dict[str, float]:
    if cfg.seat_weights:
        return {s: cfg.seat_weights.get(s, 0.0) for s in vehicle.seats}
    return {s.name: 1.0 if s.row == "front" else 0.5 for s in vehicle.seats.values()}


def _own_seat(o: OutputPlan) -> str | None:
    return o.group.split("_")[1] if o.group.startswith("HR_") else None


def _relevant(o: OutputPlan, meas: MeasurementSet) -> np.ndarray:
    seat = _own_seat(o)
    return meas.seat_mics(seat) if seat else np.arange(len(meas.mics))


def _preset_mics(meas: MeasurementSet, vehicle: VehicleProfile, preset: str, relevant: np.ndarray) -> np.ndarray:
    seats = set(vehicle.presets[preset])
    idx = np.array([i for i in relevant if meas.mics[i].seat in seats], dtype=int)
    return idx if idx.size else relevant


def _weights(meas: MeasurementSet, idx: np.ndarray, seat_w: dict[str, float]) -> np.ndarray:
    counts: dict[str, int] = {}
    for i in idx:
        counts[meas.mics[i].seat] = counts.get(meas.mics[i].seat, 0) + 1
    w = np.array([seat_w.get(meas.mics[i].seat, 0.0) / counts[meas.mics[i].seat] for i in idx])
    if w.sum() <= 0:
        w = np.ones(len(idx))
    return w / w.sum()


def _fit_band(o: OutputPlan, topology: Topology) -> tuple[float, float]:
    hp = [f.fc_hz for f in o.filters if f.type == "hp"]
    lp = [f.fc_hz for f in o.filters if f.type == "lp"]
    lo = max(hp) if hp else o.module.f_min_hz
    if o.group == SUB_GROUP:
        tops = [g.redirect.fc_hz for g in topology.groups.values()
                if g.redirect and g.redirect.targets[0][0] == SUB_GROUP]
        tops += [f.fc_hz for f in topology.input_filters.get(SUB_GROUP, ())]
        hi = max(tops) if tops else o.module.f_max_hz
    else:
        hi = min(lp) if lp else min(o.module.f_max_hz, 18000.0)
    return max(lo * 1.2, 25.0), hi / 1.2


def _expected_arrival(o: OutputPlan, slot_pos, mic_pos, fs: int) -> float:
    d = o.module.descriptor
    return (distance(slot_pos, mic_pos) + d.acoustic_offset_mm / 1000) / SPEED_OF_SOUND_M_S + d.latency_samples / fs


def _weighted_db_mean(p: np.ndarray, w: np.ndarray) -> float:
    """Mean over microphones (weighted) and frequency of the level in dB."""
    return float(np.sum(w * np.mean(db(np.abs(p) ** 2), axis=-1), axis=-1))


# ---- step 1: checks ----------------------------------------------------------------------

def check_installation(topology: Topology, vehicle: VehicleProfile, meas: MeasurementSet,
                       cfg: CalibrationConfig) -> tuple[list[OutputCheck], list[Issue]]:
    checks, issues = [], []
    for o in topology.outputs:
        snr = float(np.median(meas.snr_db[o.slot]))
        if snr < cfg.min_snr_db:
            checks.append(OutputCheck(o.slot, snr, None, None, 1, "dead"))
            issues.append(Issue("error", "no-signal", f"SNR {snr:.0f} dB: module silent or disconnected", o.slot))
            continue
        if o.group == SUB_GROUP:
            # Low-frequency arrival and polarity are not reliable from an impulse response; the sub
            # is aligned by the phase search in step 4, which also chooses its polarity.
            checks.append(OutputCheck(o.slot, snr, None, None, 1, "ok"))
            continue

        polarity = 1 if np.sum(meas.polarity[o.slot]) >= 0 else -1
        measured = meas.arrival_s[o.slot]
        errors = {}
        for sid, slot in vehicle.slots.items():
            if slot.pos is None:
                continue
            expected = np.array([_expected_arrival(o, slot.pos, m.pos, meas.fs) for m in meas.mics])
            errors[sid] = float(np.median(np.abs(measured - expected))) * 1000
        own = errors[o.slot]
        best = min(errors, key=errors.get)
        tol = cfg.slot_tolerance_ms
        if own > tol and best != o.slot and errors[best] < 0.5 * own:
            status = "wrong-slot"
            issues.append(Issue("error", "slot-mismatch",
                                f"measures like {best} (timing error {own:.2f} ms here vs {errors[best]:.2f} ms there); "
                                "check the harness connector", o.slot))
        elif own > tol:
            status = "arrival-mismatch"
            issues.append(Issue("warning", "arrival-mismatch",
                                f"arrival times differ from the vehicle profile by {own:.2f} ms", o.slot))
        elif polarity < 0:
            status = "reversed"
            issues.append(Issue("warning", "reversed-polarity",
                                "module is wired with reversed polarity; compensated in the DSP", o.slot))
        else:
            status = "ok"
        checks.append(OutputCheck(o.slot, snr, round(own, 3), best, polarity, status))
    return checks, issues


# ---- main ----------------------------------------------------------------------------------

def calibrate(topology: Topology, vehicle: VehicleProfile, meas: MeasurementSet,
              config: CalibrationConfig | None = None) -> CalibrationResult:
    cfg = config or CalibrationConfig()
    fs, f = meas.fs, meas.freqs
    outputs = topology.outputs
    checks, issues = check_installation(topology, vehicle, meas, cfg)
    if any(i.level == "error" for i in issues):
        return CalibrationResult(False, None, checks, issues)

    polarity = {c.slot: c.polarity for c in checks if c.polarity < 0}
    seat_w = _seat_weights(vehicle, cfg)
    target = cfg.target.db(f)
    H = {slot: h.astype(complex) for slot, h in meas.H.items()}

    def fit(o: OutputPlan, idx: np.ndarray) -> tuple[Peq, ...]:
        w = _weights(meas, idx, seat_w)
        per_mic = smooth_power(f, np.abs(H[o.slot][idx]) ** 2)
        avg = np.sum(w[:, None] * per_mic, axis=0)
        spread = np.std(db(per_mic), axis=0)
        if bands[o.slot][0] >= bands[o.slot][1]:
            return ()
        return tuple(fit_peq(f, db(avg) - target, bands[o.slot], fs, spatial_std_db=spread, limits=cfg.limits))

    # Step 2: cabin EQ per output. Subwoofers serve every seat and the bass balance differs
    # strongly between rows, so their EQ is fitted per preset (step 3) instead.
    bands = {o.slot: _fit_band(o, topology) for o in outputs}
    eq: dict[str, tuple[Peq, ...]] = {o.slot: fit(o, _relevant(o, meas)) for o in outputs if o.group != SUB_GROUP}
    preset_eq: dict[str, dict[str, tuple[Peq, ...]]] = {}

    # Step 3: levels and delays per preset (delays in seconds until the end).
    delays: dict[str, dict[str, float]] = {}
    gains: dict[str, dict[str, float]] = {}
    for p in sorted(vehicle.presets):
        level, arrival = {}, {}
        preset_eq[p] = {}
        for o in outputs:
            idx = _preset_mics(meas, vehicle, p, _relevant(o, meas))
            if o.group == SUB_GROUP:
                preset_eq[p][o.slot] = fit(o, idx)
            w = _weights(meas, idx, seat_w)
            avg = smooth_power(f, np.sum(w[:, None] * np.abs(H[o.slot][idx]) ** 2, axis=0))
            lo, hi = bands[o.slot]
            m = (f >= lo) & (f <= hi)
            filters = eq.get(o.slot, ()) + preset_eq[p].get(o.slot, ())
            corrected = db(avg) + peq_db(filters, f, fs) - target
            level[o.slot] = float(np.mean(corrected[m])) if m.any() else 0.0
            if o.group != SUB_GROUP:
                arrival[o.slot] = float(np.median(meas.arrival_s[o.slot][idx]))
        quietest = min(level.values())
        gains[p] = {o.slot: quietest - level[o.slot] + o.module.trim_db for o in outputs}
        latest = max(arrival.values()) if arrival else 0.0
        delays[p] = {o.slot: (latest - arrival[o.slot]) if o.slot in arrival else 0.0 for o in outputs}

    def make_tune() -> Tune:
        presets = {}
        for p in delays:
            base = min(delays[p].values())
            presets[p] = {s: OutputTune(round((d - base) * fs), round(gains[p][s], 2)) for s, d in delays[p].items()}
        return Tune("measured", topology.hash, fs, presets, eq=dict(eq), polarity=dict(polarity),
                    preset_eq={p: dict(v) for p, v in preset_eq.items()})

    # Step 3b: several subwoofers, optimized together.
    subs = [o for o in outputs if o.group == SUB_GROUP]
    bass: dict[str, dict[str, Any]] = {}
    if len(subs) >= 2 and cfg.multi_sub:
        bass = _joint_subs(topology, vehicle, meas, H, cfg, seat_w, [o.slot for o in subs], bands, gains, delays,
                           polarity, preset_eq, make_tune, target, issues)

    # Step 4: subwoofer delay and polarity.
    mains = [ch for ch in ("FL", "FR") if topology.routing.get(ch) == ((ch, 0.0),)]
    if subs and mains:
        _align_subs(topology, vehicle, meas, H, cfg, seat_w, subs, mains, make_tune(), delays, polarity, issues)

    # Step 5: crossover fine alignment.
    _align_crossovers(topology, vehicle, meas, H, cfg, seat_w, delays, make_tune, issues)

    tune = make_tune()
    result = CalibrationResult(True, tune, checks, issues)
    result.bass = bass
    _verify(topology, vehicle, meas, H, cfg, tune, result)
    return result


def bass_spread_db(resp: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Seat-to-seat variation: weighted standard deviation across microphones of the level in
    dB, per frequency. resp (..., mics, freqs) complex; returns (..., freqs)."""
    L = db(np.abs(resp) ** 2)
    mu = np.sum(w[:, None] * L, axis=-2, keepdims=True)
    return np.sqrt(np.sum(w[:, None] * (L - mu) ** 2, axis=-2))


def _joint_subs(topology, vehicle, meas, H, cfg, seat_w, slots, bands, gains, delays, polarity, preset_eq,
                make_tune, target, issues) -> dict[str, dict[str, Any]]:
    f, fs = meas.freqs, meas.fs
    band = (f >= cfg.multi_sub_band_hz[0]) & (f <= cfg.multi_sub_band_hz[1])
    fb = f[band]
    d = np.arange(-cfg.multi_sub_delay_ms, cfg.multi_sub_delay_ms + 1e-9, cfg.multi_sub_step_ms) / 1000
    g_lin = 10 ** (np.asarray(cfg.multi_sub_gains_db) / 20)
    shift = np.exp(-2j * np.pi * d[:, None] * fb[None, :])                     # (D, Fb)
    report: dict[str, dict[str, Any]] = {}
    first = True
    # The preset with the most seats first: it decides the polarities, which hold for every preset.
    for p in sorted(vehicle.presets, key=lambda q: (-len(vehicle.presets[q]), q)):
        idx = _preset_mics(meas, vehicle, p, np.arange(len(meas.mics)))
        w = _weights(meas, idx, seat_w)

        def level_rel(resp: np.ndarray, w: np.ndarray = w) -> float:
            pw = np.sum(w[:, None] * np.abs(resp) ** 2, axis=0)
            return float(np.mean((db(pw) - target)[band]))

        def responses(p: str = p, idx: np.ndarray = idx) -> dict[str, np.ndarray]:
            e = channel_to_outputs(build_graph(topology, make_tune()), SUB_GROUP, f, p)
            return {s: H[s][idx] * e[f"o:{s}"] for s in slots}

        ref_level = level_rel(responses()[slots[0]])            # one sub as calibrated (its own EQ)
        for s in slots:
            preset_eq[p][s] = ()                                 # replaced by a shared EQ below
        T = responses()
        start = sum(T.values())
        spread0 = float(np.mean(bass_spread_db(start[:, band], w)))
        level0 = level_rel(start)
        par = {s: [0.0, 1.0, 1] for s in slots}                  # delay (s), gain (linear), polarity

        def part(s: str, T: dict = T, par: dict = par) -> np.ndarray:
            return T[s][:, band] * par[s][1] * par[s][2] * np.exp(-2j * np.pi * par[s][0] * fb)

        for _ in range(3):                                       # coordinate descent over the extra subs
            for s in slots[1:]:
                rest = sum(part(o) for o in slots if o != s)
                best = (np.inf, None)
                for pol in ((1, -1) if first else (1,)):
                    cand = rest[None, None] + (g_lin[:, None, None, None] * pol) * T[s][None, None, :, band] * shift[None, :, None, :]
                    sp = np.mean(bass_spread_db(cand, w), axis=-1)                     # (G, D)
                    pw = np.sum(w[None, None, :, None] * np.abs(cand) ** 2, axis=2)
                    lv = np.mean(db(pw) - target[band], axis=-1)
                    score = sp + cfg.multi_sub_level_weight * np.maximum(0.0, level0 - lv)
                    k = np.unravel_index(int(np.argmin(score)), score.shape)
                    if score[k] < best[0]:
                        best = (float(score[k]), (float(d[k[1]]), float(g_lin[k[0]]), pol))
                par[s] = list(best[1])
        for s in slots:
            delays[p][s] += par[s][0]
            gains[p][s] += 20 * math.log10(par[s][1])
            if first and par[s][2] < 0:
                polarity[s] = -polarity.get(s, 1)
        # one shared EQ for the sum, then the sum gets the level one calibrated sub had
        T = responses()
        total = sum(T.values())
        per_mic = smooth_power(f, np.abs(total) ** 2)
        avg = np.sum(w[:, None] * per_mic, axis=0)
        shared = tuple(fit_peq(f, db(avg) - target, bands[slots[0]], fs, spatial_std_db=np.std(db(per_mic), axis=0),
                               limits=cfg.limits))
        for s in slots:
            preset_eq[p][s] = shared
        total = sum(responses().values())
        trim = ref_level - level_rel(total)
        for s in slots:
            gains[p][s] += trim
        total = sum(responses().values())
        spread1 = float(np.mean(bass_spread_db(total[:, band], w)))
        report[p] = {"spreadBeforeDb": round(spread0, 2), "spreadAfterDb": round(spread1, 2),
                     "subs": {s: {"delayMs": round(par[s][0] * 1000, 2), "gainDb": round(20 * math.log10(par[s][1]), 1),
                                  "polarity": par[s][2]} for s in slots}}
        issues.append(Issue("info", "multi-sub",
                            f"{len(slots)} subwoofers optimized together in preset {p}: seat-to-seat spread "
                            f"{cfg.multi_sub_band_hz[0]:.0f}-{cfg.multi_sub_band_hz[1]:.0f} Hz {spread0:.1f} -> {spread1:.1f} dB",
                            slots[0]))
        first = False
    return report


def _align_subs(topology, vehicle, meas, H, cfg, seat_w, subs, mains, tune, delays, polarity, issues) -> None:
    f = meas.freqs
    band = (f >= cfg.sub_band_hz[0]) & (f <= cfg.sub_band_hz[1])
    fb = f[band]
    graph = build_graph(topology, tune)
    sub_slots = {o.slot for o in subs}
    d = np.arange(cfg.sub_search_ms[0], cfg.sub_search_ms[1] + 1e-9, cfg.sub_step_ms) / 1000
    shift = np.exp(-2j * np.pi * d[:, None] * fb[None, :])                     # (D, Fb)

    scores: dict[str, dict[int, np.ndarray]] = {}
    for p in sorted(vehicle.presets):
        idx = _preset_mics(meas, vehicle, p, np.arange(len(meas.mics)))
        w = _weights(meas, idx, seat_w)
        main = np.zeros((len(idx), len(fb)), dtype=complex)
        sub = np.zeros_like(main)
        for ch in mains:
            for oid, e in channel_to_outputs(graph, ch, fb, p).items():
                slot = oid[2:]
                term = H[slot][idx][:, band] * e
                if slot in sub_slots:
                    sub += term
                else:
                    main += term
        scores[p] = {}
        for pol in (1, -1):
            total = main[None] + pol * sub[None] * shift[:, None, :]          # (D, M, Fb)
            scores[p][pol] = np.sum(w[None, :] * np.mean(db(np.abs(total) ** 2), axis=2), axis=1)

    pol = max((1, -1), key=lambda s: sum(scores[p][s].max() for p in scores))
    if pol < 0:
        for o in subs:
            polarity[o.slot] = -polarity.get(o.slot, 1)
        issues.append(Issue("info", "sub-polarity", "subwoofer polarity inverted for best summation", subs[0].slot))
    for p in scores:
        best = float(d[int(np.argmax(scores[p][pol]))])
        for o in subs:
            delays[p][o.slot] += best          # negative values are fine: delays are re-based later


def _align_crossovers(topology, vehicle, meas, H, cfg, seat_w, delays, make_tune, issues) -> None:
    f, fs = meas.freqs, meas.fs
    steps = np.arange(-round(cfg.xo_search_ms * fs / 1000), round(cfg.xo_search_ms * fs / 1000) + 1) / fs
    for name, plan in topology.groups.items():
        if len(plan.tiers) < 2 or topology.routing.get(name) != ((name, 0.0),):
            continue
        for j, xo in enumerate(plan.crossovers):
            upper = {m.slot for t in plan.tiers[j + 1:] for m in t.modules}
            band = (f >= xo.fc_hz / math.sqrt(2)) & (f <= xo.fc_hz * math.sqrt(2))
            fb = f[band]
            shift = np.exp(-2j * np.pi * steps[:, None] * fb[None, :])
            graph = build_graph(topology, make_tune())
            for p in sorted(vehicle.presets):
                idx = _preset_mics(meas, vehicle, p, np.arange(len(meas.mics)))
                w = _weights(meas, idx, seat_w)
                lower_sum = np.zeros((len(idx), len(fb)), dtype=complex)
                upper_sum = np.zeros_like(lower_sum)
                for oid, e in channel_to_outputs(graph, name, fb, p).items():
                    term = H[oid[2:]][idx][:, band] * e
                    if oid[2:] in upper:
                        upper_sum += term
                    else:
                        lower_sum += term
                total = lower_sum[None] + upper_sum[None] * shift[:, None, :]
                score = np.sum(w[None, :] * np.mean(db(np.abs(total) ** 2), axis=2), axis=1)
                k0 = len(steps) // 2
                k = int(np.argmax(score))
                if score[k] - score[k0] >= cfg.xo_min_gain_db:
                    for s in upper:
                        delays[p][s] += float(steps[k])
                    issues.append(Issue("info", "xo-aligned",
                                        f"{xo.lower}/{xo.upper} at {xo.fc_hz:g} Hz: upper tiers shifted "
                                        f"{steps[k] * 1000:+.3f} ms (+{score[k] - score[k0]:.1f} dB) in preset {p}", name))


def _seat_curve(graph, H, meas, f, mains, preset, seat) -> np.ndarray:
    idx = meas.seat_mics(seat)
    p = predict_at_mics(graph, H, f, mains, preset, idx)
    return db(smooth_power(f, np.mean(np.abs(p) ** 2, axis=0), 1 / 6))


def _verify(topology, vehicle, meas, H, cfg, tune, result: CalibrationResult) -> None:
    f = meas.freqs
    mains = [ch for ch in ("FL", "FR") if ch in topology.routing]
    if not mains:
        return
    before_graph = build_graph(topology, safe_default_tune(topology, vehicle, meas.fs))
    after_graph = build_graph(topology, tune)
    target = cfg.target.db(f)
    band = (f >= cfg.metric_band_hz[0]) & (f <= cfg.metric_band_hz[1])
    norm = (f >= 300) & (f <= 3000)
    curves: dict[str, Any] = {"freqs": f, "target": target, "seats": {}}
    for p in sorted(vehicle.presets):
        for seat in vehicle.presets[p]:
            entry = {}
            for label, graph in (("before", before_graph), ("after", after_graph)):
                c = _seat_curve(graph, H, meas, f, mains, p, seat)
                c = c - np.mean((c - target)[norm])          # align to target in the midrange
                dev = c - target
                entry[label] = float(np.sqrt(np.mean((dev[band] - dev[band].mean()) ** 2)))
                curves["seats"].setdefault((p, seat), {})[label] = c
            result.metrics[(p, seat)] = entry
    result.curves = curves
