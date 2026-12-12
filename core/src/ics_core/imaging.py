"""Stereo imaging per seat: where a centred voice appears to a listener in that seat.

Every seat in a car is off-centre, so the nearer front speaker is louder and earlier and a phantom
centre image (a singer panned to the middle) is pulled towards the nearer door [Toole2018]. Real
systems answer this in three ways, and this module predicts and checks all of them:

1. Per-seat presets: delays and levels aligned for one seat (the calibration does this from the
   microphones; a tuner then centres the image by ear with small delay and level offsets).
2. A centre speaker fed by an upmixer: the direct, centred part of the music plays from a real
   source in the middle, so the image no longer depends on seat geometry (Logic 7, QuantumLogic).
3. Listening in the seat: the prediction below is checked against a person's own ears on
   headphones (the app's "where is the voice?" test).

Prediction: a simplified binaural localization model, run on the ear signals of a listener in the
seat (cabin + measured or modelled head, the same responses the headphone renderer uses).

- Only the first few milliseconds after the first arrival count (the precedence effect: early
  sound dominates the perceived direction [Litovsky1999]); the window is long enough to hold
  both front speakers, so their summing localization is included.
- Interaural time difference (ITD), 200 Hz - 1.4 kHz: generalized cross-correlation of the two ears.
- Interaural level difference (ILD) per third-octave band, 1.6 - 8 kHz.
- Arrival-time differences between speakers: steady-state ear cues cannot predict them (with
  time panning the cues disagree across frequency [Pulkki1999]); listeners follow
  onsets. So each speaker group is time-aligned to the earliest one and weighted down by the
  level difference that gives the same image shift (time-intensity trading, from the published
  curve below [WittekTheile2002]). The earliest group leads, as in the precedence effect.
- Each cue is turned into an azimuth with the same head's free-field cues as the reference (a source
  straight in front of the listener at 0 deg, negative to the left), and the ITD azimuth weighs
  most: low-frequency ITD dominates localization when cues conflict [WightmanKistler1992].
- Image spread: disagreement between the cues (a wide or split image). Interaural coherence of the
  early sound (IACC, 200 Hz - 4 kHz) [ISO3382]: high values mean a compact image.

Validated against published phantom-source data for a standard stereo pair (+-30 deg): the image
moves 25/50/75/100% of the way to one speaker for 3/6.5/11/18 dB or 0.23/0.48/0.81/1.5 ms
[WittekTheile2002] (scorecard check "image-model").
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

FS = 48000
ITD_BAND_HZ = (200.0, 1400.0)
ILD_BANDS_HZ = (1600.0, 2000.0, 2500.0, 3150.0, 4000.0, 5000.0, 6300.0, 8000.0)
IACC_BAND_HZ = (200.0, 4000.0)
W_ITD = 0.6                       # share of the low-frequency time cue in the combined azimuth
WINDOW_PRE_S = 0.0005             # before the first arrival
WINDOW_S = 0.0015            # early window after the first arrival: the direct sound of each group
TAPER_S = 0.001
MAX_ITD_S = 0.0008            # a little beyond the largest ITD of a human head (~0.7 ms)
AZ_LIMIT_ITD = 80.0
AZ_LIMIT_ILD = 60.0
MIN_ILD_SPAN_DB = 4.0             # a band whose ILD changes less than this over +-60 deg is not used

# Published localization curve (stereo pair at +-30 deg): fraction of full shift -> (dB, ms).
PHANTOM_SHIFT = ((0.25, 3.0, 0.23e-3), (0.50, 6.5, 0.48e-3), (0.75, 11.0, 0.81e-3), (1.00, 18.0, 1.5e-3))


def equivalent_level_db(dt_s: float) -> float:
    """Level difference with the same image shift as a time difference (published curve, clamped at 100%)."""
    t = np.array([0.0] + [r[2] for r in PHANTOM_SHIFT])
    d = np.array([0.0] + [r[1] for r in PHANTOM_SHIFT])
    return float(np.interp(abs(dt_s), t, d))


def onset_s(H: np.ndarray, fs: int = FS) -> float | None:
    """First arrival (s) of (2, F) ear spectra: first time the envelope reaches half its peak (-6 dB),
    either ear. A lower threshold trips on the pre-ringing of measured HRTFs and of filters."""
    from scipy.signal import hilbert

    n = 2 * (H.shape[-1] - 1)
    env = np.max(np.abs(hilbert(np.fft.irfft(H, n), axis=-1)), axis=0)
    peak = float(env.max())
    if peak <= 1e-12:
        return None
    return int(np.argmax(env >= peak * 0.5)) / fs


def precedence_sum(parts: dict[str, np.ndarray], freqs: np.ndarray) -> tuple[np.ndarray, dict[str, float]]:
    """Combine per-group ear spectra: align every group to the earliest, weight by the trading curve.

    Returns the combined (2, F) spectra and each group's lag behind the earliest (s).
    """
    onsets = {k: onset_s(H) for k, H in parts.items()}
    onsets = {k: t for k, t in onsets.items() if t is not None}
    if not onsets:
        return np.zeros((2, len(freqs)), dtype=complex), {}
    t0 = min(onsets.values())
    out = np.zeros((2, len(freqs)), dtype=complex)
    lags = {}
    for k, t in onsets.items():
        lag = t - t0
        lags[k] = lag
        g = 10 ** (-equivalent_level_db(lag) / 20) * np.exp(2j * np.pi * freqs * lag)   # align, weight
        out += parts[k] * g[None, :]
    return out, lags


@dataclass
class Image:
    azimuth_deg: float                 # combined: 0 = straight ahead, negative = left
    itd_us: float                      # positive: left ear leads
    azimuth_itd_deg: float
    azimuth_ild_deg: float | None
    band_azimuths: dict[str, float]    # "ITD" and each ILD band
    spread_deg: float
    iacc: float

    def as_dict(self) -> dict[str, Any]:
        return {"azimuthDeg": round(self.azimuth_deg, 1), "itdUs": round(self.itd_us, 1),
                "azimuthItdDeg": round(self.azimuth_itd_deg, 1),
                "azimuthIldDeg": None if self.azimuth_ild_deg is None else round(self.azimuth_ild_deg, 1),
                "bands": {k: round(v, 1) for k, v in self.band_azimuths.items()},
                "spreadDeg": round(self.spread_deg, 1), "iacc": round(self.iacc, 3)}


def early_window(h: np.ndarray, fs: int = FS) -> np.ndarray:
    """Window a (2, n) binaural impulse response to the early part after the first arrival."""
    env = np.max(np.abs(h), axis=0)
    peak = float(env.max())
    if peak <= 0:
        return h
    onset = int(np.argmax(env >= peak * 0.1))           # first sample within 20 dB of the peak
    a = max(0, onset - int(WINDOW_PRE_S * fs))
    b = onset + int(WINDOW_S * fs)
    t = int(TAPER_S * fs)
    w = np.zeros(h.shape[-1])
    w[a:b] = 1.0
    end = min(b + t, len(w))
    w[b:end] = 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, t)[: end - b])
    return h * w[None, :]


def _band(freqs: np.ndarray, lo: float, hi: float) -> np.ndarray:
    return (freqs >= lo) & (freqs < hi)


def _gcc(xl: np.ndarray, xr: np.ndarray, f: np.ndarray, lags: np.ndarray) -> tuple[float, float]:
    """Lag of the cross-correlation peak (t_R - t_L) and the normalized peak value."""
    cross = xl * np.conj(xr)
    r = np.real(np.exp(-2j * np.pi * np.outer(lags, f)) @ cross)
    norm = math.sqrt(float(np.sum(np.abs(xl) ** 2) * np.sum(np.abs(xr) ** 2))) or 1.0
    k = int(np.argmax(r))
    # Parabolic interpolation around the peak for sub-grid resolution.
    if 0 < k < len(r) - 1:
        y0, y1, y2 = r[k - 1], r[k], r[k + 1]
        den = y0 - 2 * y1 + y2
        d = 0.5 * (y0 - y2) / den if den != 0 else 0.0
        lag = float(lags[k] + d * (lags[1] - lags[0]))
    else:
        lag = float(lags[k])
    return lag, float(r[k] / norm)


def raw_cues(H: np.ndarray, freqs: np.ndarray) -> tuple[float, np.ndarray]:
    """ITD (s, positive = left ear leads) and ILD per band (dB, positive = left louder) of (2, F) spectra."""
    lags = np.linspace(-MAX_ITD_S, MAX_ITD_S, 161)
    m = _band(freqs, *ITD_BAND_HZ)
    itd, _ = _gcc(H[0, m], H[1, m], freqs[m], lags)
    ild = np.empty(len(ILD_BANDS_HZ))
    for i, fc in enumerate(ILD_BANDS_HZ):
        b = _band(freqs, fc / 2 ** (1 / 6), fc * 2 ** (1 / 6))
        pl, pr = np.sum(np.abs(H[0, b]) ** 2), np.sum(np.abs(H[1, b]) ** 2)
        ild[i] = 10 * math.log10(max(pl, 1e-30) / max(pr, 1e-30))
    return itd, ild


def _monotone_inverse(az: np.ndarray, cue: np.ndarray, limit: float) -> tuple[np.ndarray, np.ndarray] | None:
    """(cue, az) table on [-limit, limit], made monotone (cue decreasing with az: left = positive)."""
    keep = np.abs(az) <= limit
    a, c = az[keep], -cue[keep]                         # -cue increases with az
    c = np.maximum.accumulate(c)
    c = c + np.arange(len(c)) * 1e-9                    # strictly increasing for interpolation
    return c, a


def _invert(table: tuple[np.ndarray, np.ndarray], value: float) -> float:
    c, a = table
    return float(np.interp(-value, c, a))


class Localizer:
    """Reference cues of one head (free field, ear height) and the cue-to-azimuth inversion."""

    def __init__(self, head: Any, freqs: np.ndarray, step_deg: float = 1.0) -> None:
        self.freqs = np.asarray(freqs, dtype=float)
        forward, right, _ = head.axes()
        self.az = np.arange(-90.0, 90.0 + step_deg / 2, step_deg)
        rad = np.radians(self.az)
        dirs = np.cos(rad)[:, None] * forward[None, :] + np.sin(rad)[:, None] * right[None, :]
        H = head.response(dirs, self.freqs)                                # (K, 2, F)
        itd = np.empty(len(self.az))
        ild = np.empty((len(self.az), len(ILD_BANDS_HZ)))
        for k in range(len(self.az)):
            itd[k], ild[k] = raw_cues(H[k], self.freqs)
        self.ref_itd, self.ref_ild = itd, ild
        self._itd_table = _monotone_inverse(self.az, itd, AZ_LIMIT_ITD)
        self._ild_tables: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        sixty = np.abs(np.abs(self.az) - AZ_LIMIT_ILD) < step_deg / 2
        for i in range(len(ILD_BANDS_HZ)):
            span = float(np.ptp(ild[sixty, i])) if sixty.any() else 0.0
            if span >= MIN_ILD_SPAN_DB:
                self._ild_tables[i] = _monotone_inverse(self.az, ild[:, i], AZ_LIMIT_ILD)

    def locate(self, H: np.ndarray, *, windowed: bool = False, fs: int = FS) -> Image:
        """Image of (2, F) ear spectra on self.freqs (an rfft grid). windowed: already early-windowed."""
        n = 2 * (len(self.freqs) - 1)
        if not windowed:
            h = early_window(np.fft.irfft(H, n), fs)
            H = np.fft.rfft(h, n)
        else:
            h = np.fft.irfft(H, n)
        itd, ild = raw_cues(H, self.freqs)
        az_itd = _invert(self._itd_table, itd)
        bands = {"ITD": az_itd}
        ild_az = []
        for i, table in self._ild_tables.items():
            a = _invert(table, float(ild[i]))
            bands[f"{ILD_BANDS_HZ[i]:g}"] = a
            ild_az.append(a)
        az_ild = float(np.median(ild_az)) if ild_az else None
        az = az_itd if az_ild is None else W_ITD * az_itd + (1 - W_ITD) * az_ild
        spread = float(np.std(list(bands.values())))
        return Image(az, itd * 1e6, az_itd, az_ild, bands, spread, iacc(h, fs))


def iacc(h: np.ndarray, fs: int = FS) -> float:
    """Interaural cross-correlation coefficient of (2, n) early responses, band-limited, lags +-1 ms."""
    n = h.shape[-1]
    f = np.fft.rfftfreq(n, 1 / fs)
    X = np.fft.rfft(h, n)
    X[:, ~_band(f, *IACC_BAND_HZ)] = 0
    x = np.fft.irfft(X, n)
    L = int(MAX_ITD_S * fs)
    cc = np.correlate(x[0], x[1], mode="full")
    mid = n - 1
    norm = math.sqrt(float(np.sum(x[0] ** 2) * np.sum(x[1] ** 2))) or 1.0
    return float(np.max(np.abs(cc[mid - L: mid + L + 1])) / norm)


# ---- free-field stereo pair (model validation) ---------------------------------------------------

def stereo_pair(head: Any, freqs: np.ndarray, *, icld_db: float = 0.0, ictd_s: float = 0.0,
                half_angle_deg: float = 30.0, distance_m: float = 2.0) -> np.ndarray:
    """Ear spectra (2, F) of an anechoic stereo pair at +-half_angle playing one signal.

    icld_db / ictd_s > 0 make the LEFT speaker louder / earlier (the image moves left).
    """
    from .cabin import SPEED_OF_SOUND_M_S
    forward, right, _ = head.axes()
    freqs = np.asarray(freqs, dtype=float)
    out = np.zeros((2, len(freqs)), dtype=complex)
    w = 2 * np.pi * freqs
    base = distance_m / SPEED_OF_SOUND_M_S
    for sign, gain_db, delay in ((-1, icld_db / 2, 0.0), (1, -icld_db / 2, ictd_s)):
        a = math.radians(sign * half_angle_deg)
        d = math.cos(a) * forward + math.sin(a) * right
        hr = head.response(d[None, :], freqs)[0]
        out += hr * 10 ** (gain_db / 20) * np.exp(-1j * w * (base + delay))[None, :] / distance_m
    return out


# ---- cabin: ear spectra of a tune at a seat ------------------------------------------------------

def seat_spectra(irs_seat: dict[str, np.ndarray], n: int | None = None) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """rfft of each slot's binaural response at one seat: (freqs, {slot: (2, F)})."""
    n = n or next(iter(irs_seat.values())).shape[-1]
    return np.fft.rfftfreq(n, 1 / FS), {slot: np.fft.rfft(ir, n) for slot, ir in irs_seat.items()}


def ear_response(graph: dict[str, Any], preset: str, freqs: np.ndarray, ears: dict[str, np.ndarray],
                 feeds: dict[str, np.ndarray | float]) -> np.ndarray:
    """(2, F) ear spectra when each virtual channel plays the source through `feeds[ch]` (gain per bin)."""
    from .sim import channel_to_outputs

    acc = np.zeros((2, len(freqs)), dtype=complex)
    for ch, g in feeds.items():
        if ch not in graph["virtualChannels"]:
            continue
        for oid, h in channel_to_outputs(graph, ch, freqs, preset).items():
            e = ears.get(oid[2:])
            if e is not None:
                acc += (h * g)[None, :] * e
    return acc


STEREO_CENTRE = {"FL": 1.0, "FR": 1.0}
UPMIX_MODES = ("stereo", "matrix", "spatial")


def upmix_feeds(freqs: np.ndarray, mode: str = "spatial", centre: float = 1.0, surround: float = 0.7,
                seconds: float = 3.0, seed: int = 11) -> dict[str, np.ndarray]:
    """Transfer from a centred mono source (L = R) to every bed channel through the engine's own upmix.

    Measured, not assumed: noise runs through engine.runtime.Upmix (the code the app plays through)
    and each channel's transfer is the cross-spectrum ratio (H1 estimate) on the rfft grid.
    """
    from scipy.signal import csd, welch

    from .engine.runtime import Upmix

    if mode == "stereo":
        return dict(STEREO_CENTRE)
    key = (len(freqs), mode, round(centre, 3), round(surround, 3))
    if key in _FEEDS:
        return _FEEDS[key]
    n = 2 * (len(freqs) - 1)
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(int(seconds * FS) + n)
    up = Upmix(mode, FS)
    if up.spatial is not None:
        up.spatial.centre, up.spatial.surround = centre, surround
    outs: dict[str, list[np.ndarray]] = {}
    m = (len(x) // 1024) * 1024
    for i in range(0, m, 1024):
        blk = x[i:i + 1024]
        for ch, y in up(blk, blk).items():
            outs.setdefault(ch, []).append(np.asarray(y, dtype=float).copy())
    _, pxx = welch(x[:m], FS, nperseg=n)
    feeds = {}
    for ch, parts in outs.items():
        y = np.concatenate(parts)
        _, pxy = csd(x[:m], y, FS, nperseg=n)
        g = pxy / np.maximum(pxx, 1e-30)
        if np.max(np.abs(g)) > 1e-3:
            feeds[ch] = g
    _FEEDS[key] = feeds
    return feeds


_FEEDS: dict[tuple, dict[str, np.ndarray]] = {}


# ---- targets ----------------------------------------------------------------------------------

def stage_centre(graph: dict[str, Any], positions: dict[str, Any], ear_z: float) -> np.ndarray | None:
    """The middle of the front stage: on the car's centre line, level with the front speakers, at ear
    height. Sound-quality tuning practice puts the singer there (in line with the rear-view mirror)."""
    xs = [positions[o["slot"]][0] for o in graph["outputs"] if o["src"] in ("g:FL", "g:FR") and o["slot"] in positions]
    if not xs:
        return None
    return np.array([float(np.mean(xs)), 0.0, ear_z])


def lateral_deg(ear: Any, point: Any) -> float:
    """Lateral angle of a point seen from a head centre (0 = median plane, negative = left)."""
    d = np.asarray(point, dtype=float) - np.asarray(ear, dtype=float)
    return math.degrees(math.asin(float(np.clip(d[1] / (np.linalg.norm(d) or 1.0), -1, 1))))


# ---- image centring (a tuner's delay and level offsets for one seat) ---------------------------

def _lr_parts(graph: dict[str, Any], preset: str, freqs: np.ndarray, ears: dict[str, np.ndarray]):
    from .sim import channel_to_outputs

    fl = channel_to_outputs(graph, "FL", freqs, preset)
    fr = channel_to_outputs(graph, "FR", freqs, preset)
    left, right = sorted(set(fl) - set(fr)), sorted(set(fr) - set(fl))
    shared = sorted(set(fl) & set(fr))

    def part(outs, ids):
        acc = np.zeros((2, len(freqs)), dtype=complex)
        for k in ids:
            if k[2:] in ears:
                acc += outs[k][None, :] * ears[k[2:]]
        return acc
    return part(fl, left), part(fl, shared), part(fr, right), part(fr, shared), left, right


CENTRING_MAX_MS = 1.0
CENTRING_MAX_DB = 3.0
STABLE_STEP_MS = 0.15             # a solution must not be this close to a jump of the image
STABLE_JUMP_DEG = 10.0


def centre_image(graph: dict[str, Any], preset: str, freqs: np.ndarray, ears: dict[str, np.ndarray],
                 loc: Localizer, target_deg: float = 0.0) -> dict[str, Any]:
    """Delay and level offsets between the left and right front groups that move the stereo centre
    image of one seat to target_deg, as a tuner does by ear.

    delayMs > 0 delays the left group (image moves right), < 0 the right group; levelDb > 0 makes the
    right group louder (split half and half). A solution next to a precedence jump (the image
    snapping to one side for a small change in timing, i.e. for a small head movement) is refused.
    """
    PL, PLs, PR, PRs, left, right = _lr_parts(graph, preset, freqs, ears)
    w = 2 * np.pi * freqs

    def az(d_ms: float, l_db: float) -> float:
        A = 10 ** (-l_db / 40) * np.exp(-1j * w * max(d_ms, 0.0) / 1e3)
        B = 10 ** (l_db / 40) * np.exp(-1j * w * max(-d_ms, 0.0) / 1e3)
        c, _ = precedence_sum({"FL": A * PL + PLs, "FR": B * PR + PRs}, freqs)
        return loc.locate(c).azimuth_deg

    def stable(d_ms: float, l_db: float, a: float) -> bool:
        return all(abs(az(d_ms + s, l_db) - a) < STABLE_JUMP_DEG for s in (-STABLE_STEP_MS, STABLE_STEP_MS))

    def cost(d_ms: float, l_db: float, a: float) -> float:
        return abs(a - target_deg) + 0.5 * abs(l_db) + 2.0 * abs(d_ms)

    before = az(0.0, 0.0)
    best = (cost(0.0, 0.0, before), 0.0, 0.0, before)
    grid = [(d, l) for d in np.arange(-CENTRING_MAX_MS, CENTRING_MAX_MS + 1e-9, 0.1)
            for l in np.arange(-CENTRING_MAX_DB, CENTRING_MAX_DB + 1e-9, 1.0)]
    for step_d, step_l, span in ((None, None, None), (0.025, 0.25, 4)):
        if step_d is not None:
            d0, l0 = best[1], best[2]
            grid = [(d0 + i * step_d, l0 + j * step_l) for i in range(-span, span + 1) for j in range(-span, span + 1)
                    if abs(d0 + i * step_d) <= CENTRING_MAX_MS and abs(l0 + j * step_l) <= CENTRING_MAX_DB]
        for d, l in grid:
            a = az(d, l)
            c = cost(d, l, a)
            if c < best[0] and stable(d, l, a):
                best = (c, float(d), float(l), a)
    _, d, l, after = best
    fs_ms = graph["sampleRate"] / 1000
    d = round(d * fs_ms) / fs_ms                                       # the engine delays in whole samples
    if d or l:
        after = az(d, l)
    if abs(after - target_deg) > abs(before - target_deg) - 1.0:       # not worth a change
        d, l, after = 0.0, 0.0, before
    return {"preset": preset, "targetDeg": round(target_deg, 1), "delayMs": round(d, 3), "levelDb": round(l, 2),
            "beforeDeg": round(before, 1), "afterDeg": round(after, 1), "left": left, "right": right}


def apply_centring(graph: dict[str, Any], adjustments: list[dict[str, Any]]) -> dict[str, Any]:
    """A copy of graph with each adjustment's delay and level offsets in its preset only."""
    import copy

    g = copy.deepcopy(graph)
    fs = g["sampleRate"]
    by_id = {o["id"]: o for o in g["outputs"]}
    for adj in adjustments:
        p, d, l = adj["preset"], adj["delayMs"], adj["levelDb"]
        if not (d or l):
            continue
        for side, ids in (("left", adj["left"]), ("right", adj["right"])):
            for oid in ids:
                po = by_id[oid]["presets"][p]
                if (side == "left") == (d > 0):
                    po["delaySamples"] = int(po["delaySamples"] + round(abs(d) * fs / 1000))
                po["gainDb"] = round(po["gainDb"] + (-l / 2 if side == "left" else l / 2), 2)
    g["imageCentring"] = [{k: a[k] for k in ("preset", "delayMs", "levelDb", "beforeDeg", "afterDeg", "targetDeg")}
                          for a in adjustments]
    return g


@dataclass
class SeatImages:
    preset: str
    source: str                                   # "stereo" or "upmix"
    seats: dict[str, Image] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"preset": self.preset, "source": self.source, "seats": {s: i.as_dict() for s, i in self.seats.items()}}


def locate_feeds(loc: Localizer, graph: dict[str, Any], preset: str, freqs: np.ndarray,
                 ears: dict[str, np.ndarray], feeds: dict[str, Any]) -> tuple[Image, dict[str, float]]:
    """Image of a source played through `feeds` at one seat, with per-channel precedence."""
    parts = {ch: ear_response(graph, preset, freqs, ears, {ch: g}) for ch, g in feeds.items()
             if ch in graph["virtualChannels"]}
    combined, lags = precedence_sum(parts, freqs)
    return loc.locate(combined), lags


def seat_images(graph: dict[str, Any], preset: str, spectra: dict[str, tuple[np.ndarray, dict[str, np.ndarray]]],
                loc: Localizer, feeds: dict[str, Any], source: str, seats: list[str] | None = None) -> SeatImages:
    out = SeatImages(preset, source)
    for seat, (f, ears) in spectra.items():
        if seats is not None and seat not in seats:
            continue
        out.seats[seat], _ = locate_feeds(loc, graph, preset, f, ears, feeds)
    return out


def single_seat_presets(graph: dict[str, Any], vehicle: Any) -> dict[str, str]:
    """preset -> its one seat, for presets tuned for a single listener."""
    return {p: seats[0] for p, seats in vehicle.presets.items() if len(seats) == 1 and p in graph["presets"]}


def report(graph: dict[str, Any], preset: str, irs: dict[str, dict[str, np.ndarray]], vehicle: Any,
           positions: dict[str, Any], head: Any, *, centre: float = 1.0, surround: float = 0.7) -> dict[str, Any]:
    """Everything the app shows about imaging at one preset: per seat and playback mode, the predicted
    image, the two targets (straight ahead, stage centre) and where each speaker is."""
    spectra = {s: seat_spectra(v) for s, v in irs.items() if v}
    if not spectra:
        return {"available": False, "reason": "no binaural responses (no cabin or no modules)"}
    f = next(iter(spectra.values()))[0]
    loc = localizer(head, f)
    has_c = "C" in graph["virtualChannels"]
    modes = [m for m in UPMIX_MODES if m == "stereo" or has_c]
    feeds = {m: upmix_feeds(f, m, centre, surround) for m in modes}
    seats = {}
    for seat, (_, ears) in spectra.items():
        ear = vehicle.seats[seat].ear
        sc = stage_centre(graph, positions, ear[2])
        row = {"stageCentreDeg": None if sc is None else round(lateral_deg(ear, sc), 1), "modes": {},
               "speakers": {slot: round(lateral_deg(ear, positions[slot]), 1) for slot in ears if slot in positions}}
        for m in modes:
            img, lags = locate_feeds(loc, graph, preset, f, ears, feeds[m])
            row["modes"][m] = {**img.as_dict(), "lagsMs": {k: round(v * 1e3, 3) for k, v in lags.items()}}
        seats[seat] = row
    return {"available": True, "preset": preset, "presetSeats": list(vehicle.presets.get(preset, ())),
            "modes": modes, "seats": seats, "head": getattr(head, "name", "model"),
            "centring": graph.get("imageCentring")}


_LOC: dict[tuple, Localizer] = {}


def localizer(head: Any, freqs: np.ndarray) -> Localizer:
    """Localizer per head and grid, cached (building one takes about a second)."""
    key = (getattr(head, "key", None) or ("model", head.radius_m, head.yaw_deg, head.pinna), len(freqs))
    if key not in _LOC:
        _LOC[key] = Localizer(head, freqs)
    return _LOC[key]
