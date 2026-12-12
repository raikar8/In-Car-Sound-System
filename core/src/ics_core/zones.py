"""Personal sound zones: music for one seat, as little of it as possible at the others.

The speakers are driven as an array. For each frequency, every speaker gets a gain and phase so
that the sound adds up at the "bright" seat and cancels at the "dark" seats. The standard
formulation is regularized pressure matching [Cheer2013], [Elliott2012]:

    minimise  |G_b q - p_t|^2  +  kappa |G_d q|^2  +  beta |q|^2

- G_b, G_d: transfer functions from every speaker to microphones around the bright and dark
  heads (6 per head, as in calibration). p_t is the target at the bright seat: what the
  calibrated tune's seat preset plays there for a centred signal (FL and FR) through all its
  non-sub speakers (their crossovers, EQ, delays and levels), delayed by a modelling delay so the
  filters can be causal. The zone therefore sounds like the tune at that seat, at the same level.
- beta limits array effort: without it the solution drives speakers hard against each other,
  which wastes excursion and falls apart as soon as a head moves [Elliott2012]. beta (in units of the mean
  eigenvalue tr(A)/L) is chosen per frequency as the smallest of 25 values that keeps the total
  drive within EFFORT_MAX_DB of the reference drive (what the tune's seat preset sends to the
  speakers); if none does, that frequency falls back to the seat's own speakers.
- Each module's protective high-pass is part of the plant, so the solver never asks a tweeter
  for bass, and part of the final filter, so the protection check still passes.

Physics sets the useful band. Below about 60 Hz the cabin is shorter than half a wavelength and its
room field moves as one pressure chamber: an array of distant speakers cannot make one seat louder
than another [Cheer2013] (only a speaker very close to a head still favours it, by its near field).
Control starts a little above the first mode, at 80 Hz. At high frequencies the sound field changes over a few centimetres, so filters fit
at the microphones stop working a little way off; there the seat's own nearby speakers
(headrests) already give the natural contrast of being close [Druyvesteyn1997]. The controlled
band is CONTROL_HZ; outside it every filter fades to the seat's own speakers.

What the design is judged on (zones-check in the scorecard): acoustic contrast (bright-seat
energy over dark-seat energy) at the design microphones and, more honestly, at ears of heads
moved the way real passengers move (robustness.py), compared with the seat's own speakers alone.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.signal import butter, sosfreqz

from .cabin import CabinModel
from .measure import mic_positions, module_chain
from .robustness import CONDITIONS, _occupants, _vehicle_for

FS = 48000
N_DESIGN = 4096                 # design grid: 11.7 Hz bins
TAPS = 2048                     # 43 ms filters
MODEL_DELAY_S = 0.008           # latency allowed for non-causal parts of the ideal solution
CONTROL_HZ = (80.0, 1600.0)
FADE_OCT = 0.5
EFFORT_MAX_DB = 6.0
BETA_MIN = 0.03                 # relative regularization: the best moved-head contrast (see docs)
DARK_WEIGHT = 100.0             # kappa: dark-seat energy counts 100x a bright-seat error
OWN_RADIUS_M = 0.65             # a seat's own speakers: within this distance of its head
SUB_KINDS = {"subwoofer"}
THIRD_OCTAVES = tuple(1000.0 * 2 ** (k / 3) for k in range(-17, 13))   # 20 Hz .. 16 kHz
VALIDATION = ("forward", "back", "lean", "taller")
REF_CHANNELS = ("FL", "FR")                           # a zone reproduces the drive a centred (phantom) signal gets
MAIN = {"FL": 0.5, "FR": 0.5, "C": 0.7071}            # mono downmix: centred content plays at the tune's level
SECOND = "ZB"                                         # channel name of a second programme


def _hp(desc, freqs: np.ndarray) -> np.ndarray:
    """The module's protective high-pass: 4th-order Butterworth at hpMinHz (24 dB down an octave below)."""
    f = float(desc.hp_min_hz or 20.0)
    sos = butter(4, f, btype="high", fs=FS, output="sos")
    return sosfreqz(sos, worN=freqs, fs=FS)[1]


def reference(hub, seat: str, slots: list[str], freqs: np.ndarray) -> np.ndarray:
    """(F, L): what the tuned graph sends to each (non-sub) slot for a centred signal (the same in FL
    and FR) with the seat's preset. Master filters are left out: zone_graph keeps the tune's master
    chain (tone, global EQ) in front of the zone filters."""
    from .sim import channel_to_outputs

    st = hub.state
    g = st.graphs.get("calibrated") or st.graphs["default"]
    g = dict(g, master={"filters": []})
    preset = seat if seat in g["presets"] else list(g["presets"])[-1]
    slot_of = {o["id"]: o["slot"] for o in g["outputs"]}
    q = np.zeros((len(freqs), len(slots)), dtype=complex)
    for ch in REF_CHANNELS:
        for oid, h in channel_to_outputs(g, ch, freqs, preset).items():
            if slot_of[oid] in slots:
                q[:, slots.index(slot_of[oid])] += h
    return q


def _third_octave_smooth(f: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Mean of x over a third octave around each frequency (x >= 0)."""
    c = np.concatenate([[0.0], np.cumsum(x)])
    lo = np.searchsorted(f, f / 2 ** (1 / 6))
    hi = np.searchsorted(f, f * 2 ** (1 / 6), side="right")
    return (c[hi] - c[lo]) / np.maximum(hi - lo, 1)


def own_drive(z: dict[str, Any], plant: Plant) -> np.ndarray:
    """(F, L): the seat's own speakers alone, each through its protective high-pass and the zone's
    seat EQ (equal level at the seat to the tune), with the modelling delay."""
    q = np.array([1.0 if s in z["own"] else 0.0 for s in plant.slots])
    hp = np.array([plant.hp[s] for s in plant.slots]).T
    eq = np.interp(np.log10(np.maximum(plant.freqs, 1.0)), np.log10(np.maximum(z["_eqF"], 1.0)), z["_eq"])
    return q[None, :] * hp * (eq * np.exp(-2j * np.pi * plant.freqs * MODEL_DELAY_S))[:, None]


def own_speakers(hub, seat: str) -> list[str]:
    """A seat's own speakers: everything (but subwoofers) within OWN_RADIUS_M of its head."""
    v = hub.state.vehicle
    ear = np.array(v.seats[seat].ear, dtype=float)
    out = []
    for slot, desc in hub.modules.items():
        if desc.kind in SUB_KINDS:
            continue
        pos = np.array(hub.physical.get(slot) or v.slots[slot].pos, dtype=float)
        if np.linalg.norm(pos - ear) <= OWN_RADIUS_M:
            out.append(slot)
    return out


class Plant:
    """Speaker -> microphone transfer functions (driver and mounting; the protective high-pass is kept
    apart in .hp, because it belongs to the filter, not to the acoustics)."""

    def __init__(self, hub, cond: dict[str, Any] | None = None, n_fft: int = 16384, ears_only: bool = False) -> None:
        st = hub.state
        v = _vehicle_for(st.vehicle, cond or {})
        self.cabin = CabinModel(v, occupants=_occupants(st.vehicle, cond or {}), fs=FS, n_fft=n_fft, seed=hub.seed)
        self.freqs = self.cabin.freqs
        self.slots = [s for s, d in hub.modules.items() if d.kind not in SUB_KINDS]
        self.hp = {s: _hp(hub.modules[s], self.freqs) for s in self.slots}
        mics = mic_positions(v)
        if ears_only:
            mics = [m for m in mics if m.index in (0, 1)]
        self.mics = mics
        self.seats = sorted({m.seat for m in mics}, key=list(v.seats).index)
        cols = []
        for slot in self.slots:
            desc = hub.modules[slot]
            src = hub.physical.get(slot) or v.slots[slot].pos
            chain = module_chain(desc, slot, self.freqs, hub.seed, FS)
            cols.append([self.cabin.transfer(src, m.pos) * chain for m in mics])
        self.G = np.transpose(np.array(cols), (2, 1, 0))          # (F, M, L)

    def rows(self, seat: str) -> np.ndarray:
        return np.array([i for i, m in enumerate(self.mics) if m.seat == seat], dtype=int)


def _fade(freqs: np.ndarray) -> np.ndarray:
    """1 inside CONTROL_HZ, 0 outside, raised-cosine over FADE_OCT octaves at each edge."""
    lf = np.log2(np.maximum(freqs, 1e-3))
    lo, hi = math.log2(CONTROL_HZ[0]), math.log2(CONTROL_HZ[1])
    a = np.clip((lf - (lo - FADE_OCT)) / FADE_OCT, 0, 1)
    b = np.clip(((hi + FADE_OCT) - lf) / FADE_OCT, 0, 1)
    return (0.5 - 0.5 * np.cos(np.pi * a)) * (0.5 - 0.5 * np.cos(np.pi * b))


def design(hub, bright: str, dark: list[str] | None = None, *, plant: Plant | None = None,
           effort_max_db: float = EFFORT_MAX_DB, dark_weight: float = DARK_WEIGHT, beta_min: float = BETA_MIN) -> dict[str, Any]:
    """Zone filters for one bright seat. Returns {slots, taps (L, TAPS), own, bright, dark, effortDb}."""
    plant = plant or Plant(hub)
    step = (len(plant.freqs) - 1) // (N_DESIGN // 2)
    f = plant.freqs[::step]
    hp = np.array([plant.hp[s][::step] for s in plant.slots]).T  # (F, L)
    G = plant.G[::step] * hp[:, None, :]                          # what each filter input drives, high-pass included
    dark = dark or [s for s in plant.seats if s != bright]
    rb = plant.rows(bright)
    rd = np.concatenate([plant.rows(s) for s in dark])
    own = own_speakers(hub, bright)
    delay = np.exp(-2j * np.pi * f * MODEL_DELAY_S)[:, None]
    ref = reference(hub, bright, plant.slots, f) * delay           # (F, L): the tune's seat preset (no subs), delayed
    Gp = plant.G[::step]
    Gb, Gd = G[:, rb, :], G[:, rd, :]
    p_t = np.einsum("fml,fl->fm", Gp[:, rb, :], ref)               # the target: the tune at the bright seat
    # Outside the controlled band the seat's own speakers take over, equalized to the target's level.
    unit = np.array([1.0 if s in own else 0.0 for s in plant.slots])[None, :] * hp
    e_t = _third_octave_smooth(f, np.mean(np.abs(p_t) ** 2, axis=1))
    e_o = _third_octave_smooth(f, np.mean(np.abs(np.einsum("fml,fl->fm", Gp[:, rb, :], unit)) ** 2, axis=1))
    eq = np.sqrt(e_t / np.maximum(e_o, 1e-12 * e_o.max()))
    eq = np.minimum(eq, 10 ** (12 / 20) * np.median(eq[(f > 200) & (f < 8000)]))   # no EQ boost where the drivers roll off
    fallback = unit * (eq[:, None] * delay)
    L = len(plant.slots)
    A0 = np.conj(np.transpose(Gb, (0, 2, 1))) @ Gb + dark_weight * np.conj(np.transpose(Gd, (0, 2, 1))) @ Gd
    rhs = np.einsum("fml,fm->fl", np.conj(Gb), p_t)
    scale = np.real(np.trace(A0, axis1=1, axis2=2)) / L
    scale = np.maximum(scale, 1e-9 * scale.max())                  # DC: every high-pass blocks it
    e_ref = np.sum(np.abs(ref) ** 2, axis=1)
    e_ref = np.maximum(e_ref, 1e-3 * e_ref.max())
    limit = e_ref * 10 ** (effort_max_db / 10)
    q = np.zeros((len(f), L), dtype=complex)                       # filter input to drive, before the high-pass
    chosen = np.full(len(f), np.nan)
    for b in np.logspace(math.log10(beta_min), 1, 25):             # smallest regularization within the effort limit
        A = A0 + (b * scale)[:, None, None] * np.eye(L)[None]
        qb = np.linalg.solve(A, rhs[..., None])[..., 0]
        ok = (np.sum(np.abs(qb * hp) ** 2, axis=1) <= limit) & np.isnan(chosen)
        q[ok], chosen[ok] = qb[ok], b
    drive = q * hp                                                 # what each speaker gets, protective high-pass included
    # Weighting the dark seats 100x costs bright-seat level. Contrast is a ratio, so a gain per
    # frequency restores the level without changing it, as far as the effort limit allows.
    e_b = _third_octave_smooth(f, np.mean(np.abs(np.einsum("fml,fl->fm", Gp[:, rb, :], drive)) ** 2, axis=1))
    gain = np.sqrt(e_t / np.maximum(e_b, 1e-30))
    gain = np.minimum(gain, np.sqrt(limit / np.maximum(np.sum(np.abs(drive) ** 2, axis=1), 1e-30)))
    drive *= gain[:, None]
    last = np.isnan(chosen)
    drive[last] = fallback[last]
    w = _fade(f)[:, None]
    W = w * drive + (1 - w) * fallback                             # outside the band: the seat's own speakers
    h = np.fft.irfft(W, N_DESIGN, axis=0)[:TAPS]                   # (TAPS, L)
    tail = TAPS // 4
    h[-tail:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, tail)))[:, None]
    effort = 10 * np.log10(np.maximum(np.sum(np.abs(drive) ** 2, axis=1), 1e-30) / e_ref)
    band = (f >= CONTROL_HZ[0]) & (f <= CONTROL_HZ[1])
    return {"slots": plant.slots, "taps": h.T.copy(), "own": own, "bright": bright, "dark": dark, "_eqF": f, "_eq": eq,
            "effortDb": float(np.max(effort[band])), "modelDelayMs": MODEL_DELAY_S * 1000}


def realized(z: dict[str, Any], plant: Plant) -> np.ndarray:
    """Each slot's filter response on the plant's grid (F, L), from the real (truncated) taps."""
    n = 2 * (len(plant.freqs) - 1)
    idx = [z["slots"].index(s) for s in plant.slots]
    return np.fft.rfft(z["taps"][idx], n, axis=1).T


def contrast(plant: Plant, W: np.ndarray, bright: str, dark: list[str]) -> dict[str, Any]:
    """Acoustic contrast per third octave: mean energy at the bright seat's mics over the dark seats'."""
    p = np.einsum("fml,fl->fm", plant.G, W)
    eb = np.abs(p[:, plant.rows(bright)]) ** 2
    ed = np.abs(p[:, np.concatenate([plant.rows(s) for s in dark])]) ** 2
    bands, c, lvl = [], [], []
    for fc in THIRD_OCTAVES:
        m = (plant.freqs >= fc / 2 ** (1 / 6)) & (plant.freqs < fc * 2 ** (1 / 6))
        if not m.any():
            continue
        bands.append(fc)
        c.append(10 * np.log10(np.mean(eb[m]) / max(np.mean(ed[m]), 1e-30)))
        lvl.append(10 * np.log10(max(np.mean(eb[m]), 1e-30)))
    return {"bands": np.array(bands), "contrastDb": np.array(c), "brightDb": np.array(lvl)}


def band_mean(res: dict[str, Any], lo: float, hi: float) -> float:
    m = (res["bands"] >= lo) & (res["bands"] <= hi)
    return float(np.mean(res["contrastDb"][m]))


def evaluate(hub, z: dict[str, Any], conditions: tuple[str, ...] = VALIDATION) -> dict[str, Any]:
    """Contrast of the zone filters and of the seat's own speakers, at the design mics and at moved heads."""
    out = {}
    for name in ("nominal", *conditions):
        cond = {} if name == "nominal" else dict(CONDITIONS[name])
        plant = Plant(hub, cond, ears_only=name != "nominal")
        zc = contrast(plant, realized(z, plant), z["bright"], z["dark"])
        rc = contrast(plant, own_drive(z, plant), z["bright"], z["dark"])
        tc = contrast(plant, reference(hub, z["bright"], plant.slots, plant.freqs), z["bright"], z["dark"])
        out[name] = {"zone": zc, "own": rc, "tune": tc}
    return out


# --------------------------------------------------------------------------- graph for the engine



class SecondProgramme:
    """A source plus a second programme on channel ZB, for "each seat its own programme".
    Anything else (upmix settings, layout) is the main source's."""

    def __init__(self, main, second) -> None:
        self.main, self.second = main, second

    def __getattr__(self, name):
        return getattr(self.__dict__["main"], name)

    def read(self, n: int) -> dict[str, np.ndarray]:
        d = dict(self.main.read(n))
        s = self.second.read(n)
        d[SECOND] = s.get("FL", next(iter(s.values())))
        return d


def zone_list(mode: str, filters: dict[str, dict[str, Any]], seat: str, levels: dict[str, float]) -> list[dict[str, Any]]:
    """The zones of an app mode. seat: one bright seat; split: driver programme / passenger second
    programme; volumes: the same programme to both front seats at their own levels."""
    if mode == "seat":
        return [{"filters": filters[seat], "channels": MAIN, "gainDb": 0.0}]
    a, b = "driver", "passenger"
    if mode == "split":
        return [{"filters": filters[a], "channels": MAIN, "gainDb": 0.0},
                {"filters": filters[b], "channels": {SECOND: 1.0}, "gainDb": 0.0}]
    if mode == "volumes":
        return [{"filters": filters[a], "channels": MAIN, "gainDb": float(levels.get(a, 0.0))},
                {"filters": filters[b], "channels": MAIN, "gainDb": float(levels.get(b, 0.0))}]
    raise ValueError(f"unknown zone mode {mode!r}")


def seats_for(mode: str, seat: str) -> list[str]:
    return [seat] if mode == "seat" else ["driver", "passenger"]


def report(hub, z: dict[str, Any]) -> dict[str, Any]:
    """For the app: contrast per third octave, zone filters vs the seat's own speakers, at the design
    mics and averaged over moved heads; plus summary numbers."""
    ev = evaluate(hub, z)
    bands = ev["nominal"]["zone"]["bands"]
    moved = [k for k in ev if k != "nominal"]
    mz = np.mean([ev[k]["zone"]["contrastDb"] for k in moved], axis=0)
    mo = np.mean([ev[k]["own"]["contrastDb"] for k in moved], axis=0)
    keep = (bands >= 40) & (bands <= 8000)
    r1 = lambda a: [round(float(x), 1) for x in a[keep]]  # noqa: E731
    lo, hi = 100.0, 1250.0
    n = ev["nominal"]
    level = n["zone"]["brightDb"] - n["tune"]["brightDb"]
    lb = (bands >= lo) & (bands <= 8000)
    return {"seat": z["bright"], "dark": z["dark"], "own": z["own"], "bands": r1(bands),
            "zone": r1(n["zone"]["contrastDb"]), "ownOnly": r1(n["own"]["contrastDb"]), "tune": r1(n["tune"]["contrastDb"]),
            "movedZone": r1(mz), "movedOwn": r1(mo), "conditions": moved, "levelDb": r1(level),
            "summary": {"zone": round(band_mean(ev["nominal"]["zone"], lo, hi), 1),
                        "ownOnly": round(band_mean(ev["nominal"]["own"], lo, hi), 1),
                        "movedZone": round(float(np.mean([band_mean(ev[k]["zone"], lo, hi) for k in moved])), 1),
                        "movedWorst": round(float(min(band_mean(ev[k]["zone"], lo, hi) for k in moved)), 1),
                        "movedOwn": round(float(np.mean([band_mean(ev[k]["own"], lo, hi) for k in moved])), 1),
                        "tune": round(band_mean(n["tune"], lo, hi), 1),
                        "levelErrorDb": round(float(np.max(np.abs(level[lb]))), 1),
                        "band": [lo, hi]},
            "effortDb": round(z["effortDb"], 1), "modelDelayMs": z["modelDelayMs"], "controlHz": list(CONTROL_HZ)}

def zone_graph(base: dict[str, Any], zones: list[dict[str, Any]]) -> dict[str, Any]:
    """A DSP graph that plays each zone's programme through that zone's filters.

    zones: [{"filters": design(...), "channels": {"FL": 0.5, "FR": 0.5}, "gainDb": 0.0}, ...]. Each
    zone sums its channels onto its own bus; every speaker has a mixing bus fed from each zone bus
    through that zone's FIR for it. Speakers no zone uses (subwoofers) stay silent: below 80 Hz the
    whole cabin hears the same bass, so a shared subwoofer would undo the zones. Outputs, ids and
    presets are the base graph's, so the engine cross-fades into it like any tune, and the
    protection check sees each module's high-pass inside its FIR.
    """
    import copy

    g = copy.deepcopy(base)
    g["edges"], g["busOrder"] = [], []                     # master (tone) filters are kept
    for k, z in enumerate(zones):
        g["busOrder"].append(f"g:ZONE{k}")
        for ch, gain in z["channels"].items():
            if ch not in g["virtualChannels"]:
                g["virtualChannels"].append(ch)            # a programme of its own (e.g. a second source)
            if gain > 0:
                g["edges"].append({"src": f"v:{ch}", "dst": f"g:ZONE{k}",
                                   "gainDb": 20 * math.log10(gain) + float(z.get("gainDb", 0.0)), "filters": []})
    for o in g["outputs"]:
        mix = f"g:OUT_{o['slot']}"
        used = False
        for k, z in enumerate(zones):
            f = z["filters"]
            if o["slot"] in f["slots"]:
                h = f["taps"][f["slots"].index(o["slot"])]
                g["edges"].append({"src": f"g:ZONE{k}", "dst": mix, "gainDb": 0.0,
                                   "filters": [{"type": "fir", "biquads": [], "fir": h.tolist()}]})
                used = True
        if used:
            g["busOrder"].append(mix)
        o.update({"src": mix if used else "g:SILENT", "eq": [], "polarity": 1, "filters": []})
        for p in o["presets"].values():
            p.update({"delaySamples": 0, "gainDb": 0.0, "eq": []})
    g["zones"] = [{"bright": z["filters"]["bright"], "own": z["filters"]["own"], "gainDb": float(z.get("gainDb", 0.0)),
                   "channels": z["channels"]} for z in zones]
    return g
