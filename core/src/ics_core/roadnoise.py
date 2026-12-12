"""Driving noise at the listener's ears, for hearing a tune the way it is used.

A car tune is never heard in silence. At motorway speed the cabin is full of 60-70 dB(A) of
noise that masks the bass and the quiet details. That is why car target curves lift the bass
and why cars raise the volume with speed. This module adds that noise to the binaural output,
so you can judge a tune in context.

Three sources, each with its own spectrum and speed law (levels are illustrative, not a
measurement of a particular car):

- Structure-borne road noise: tyre vibration carried through the suspension into the body.
  The low-frequency rumble: flat from 25 to 80 Hz, then only -6 dB per octave, so in this model
  it is also the loudest source up to about 600 Hz (real structure-borne noise falls faster).
- Airborne tyre/road noise: tread impact and air pumping, a hump around 600-1200 Hz. Both
  tyre/road parts rise with speed as ~ B log10(v), B typically 30-40 dB per decade for car
  tyres [SandbergEjsmont2002]. 35 is used.
- Wind noise: turbulence around the mirrors, pillars and seals: broadband, flat from 400 Hz to
  1 kHz and falling only 3 dB per octave above, more slowly than the other sources. Aeroacoustic
  dipole sources radiate power ~ U^6 [Curle1955], so ~ 60 log10(v). Wind takes over the treble
  first (above ~3 kHz at 100 km/h, ~2.5 kHz at 130 km/h); in dB(A) overall it passes the airborne
  tyre noise only near 145 km/h.

The overall level at 100 km/h is set by a cabin class: quiet (63 dB(A)), typical (67) and loud
(71), the range found in mid-size and compact cars.

At the ears the noise is a diffuse field: it arrives from every direction at once. Two points
a distance d apart in a diffuse field are correlated by sin(kd)/(kd) [Cook1955]. With a head
between them the ears decorrelate like two points further apart than the ears, because of the
path around the head [Lindevald1986] (their fit: about 2.2 x the ear spacing); a simpler
spacing of 0.18 m, about the ear spacing itself, is used here. The left and
right noise are synthesised with exactly that coherence. Because the renderer's head is
diffuse-field equalized, a diffuse noise with the band levels below plays back with those
levels at the eardrum of a listener with diffuse-field-flat headphones.

Calibration: an ear RMS of -25 dBFS is 80 dB SPL (SPL = dBFS + 105). The same reference is used
for the loudness control's reference level.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

SPL_OFFSET_DB = 105.0                     # dB SPL = dBFS + SPL_OFFSET_DB
REF_SPEED = 100.0
CABINS = {"quiet": 63.0, "typical": 67.0, "loud": 71.0}       # dB(A) at 100 km/h
SPEED_EXPONENT = {"road": 35.0, "tyre": 35.0, "wind": 60.0}   # dB per decade of speed
COHERENCE_D_M = 0.18
C_SOUND = 343.0

# 1/3-octave centre frequencies (IEC 61260 nominal), 20 Hz - 16 kHz
BANDS = np.array([20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000,
                  1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000], dtype=float)


def a_weight_db(f: np.ndarray) -> np.ndarray:
    """A-weighting (dB) [IEC61672]."""
    f2 = np.maximum(np.asarray(f, dtype=float), 1e-3) ** 2
    ra = 12194 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194 ** 2))
    return 20 * np.log10(ra) + 2.0


def _shape(f: np.ndarray) -> dict[str, np.ndarray]:
    """Relative 1/3-octave band levels (dB) of each source at 100 km/h, before calibration."""
    lf = np.log2(f)
    road = 0.0 - 6 * np.maximum(lf - np.log2(80), 0) - 6 * np.maximum(np.log2(25) - lf, 0)
    tyre = -18.0 - 0.5 * ((lf - np.log2(850)) / 0.75) ** 2 * 8.686 / 2      # Gaussian hump, sigma 0.75 oct
    wind = -24.0 - 3 * np.abs(lf - np.log2(1000)) * (lf > np.log2(1000)) - 9 * np.maximum(np.log2(400) - lf, 0)
    return {"road": road, "tyre": tyre, "wind": wind}


def _power_sum(levels: np.ndarray, axis: int = -1) -> np.ndarray:
    return 10 * np.log10(np.sum(10 ** (np.asarray(levels) / 10), axis=axis))


@dataclass(frozen=True)
class NoiseSpectrum:
    bands: np.ndarray                     # (B,) Hz
    by_source: dict[str, np.ndarray]      # dB SPL per band
    total: np.ndarray                     # dB SPL per band
    laeq: float                           # dB(A)
    lin: float                            # dB (unweighted)


def spectrum(speed_kmh: float, cabin: str = "typical") -> NoiseSpectrum:
    """1/3-octave band levels at the ears (dB SPL) for a speed and cabin class."""
    shape = _shape(BANDS)
    aw = a_weight_db(BANDS)
    total100 = _power_sum(np.stack(list(shape.values())), axis=0)
    cal = CABINS[cabin] - float(_power_sum(total100 + aw))
    v = max(float(speed_kmh), 0.0)
    by = {}
    for k, s in shape.items():
        delta = SPEED_EXPONENT[k] * np.log10(v / REF_SPEED) if v > 0 else -200.0
        by[k] = s + cal + delta
    total = _power_sum(np.stack(list(by.values())), axis=0)
    return NoiseSpectrum(BANDS, by, total, float(_power_sum(total + aw)), float(_power_sum(total)))


def laeq(speed_kmh: float, cabin: str = "typical") -> float:
    return spectrum(speed_kmh, cabin).laeq if speed_kmh > 0 else -np.inf


def speed_volume_offset_db(speed_kmh: float, cabin: str = "typical", amount: float = 0.5,
                           start_kmh: float = 30.0, cap_db: float = 12.0) -> float:
    """Speed-dependent volume: raise the volume by `amount` dB per dB of noise above that at start_kmh.

    Partial compensation (amount < 1) because masking of music by noise grows more slowly than the
    noise level; production systems expose it as Off / Low / Medium / High.
    """
    if amount <= 0 or speed_kmh <= start_kmh:
        return 0.0
    return float(min(amount * (laeq(speed_kmh, cabin) - laeq(start_kmh, cabin)), cap_db))


# ---- binaural synthesis -------------------------------------------------------------------------

def _band_gain_curve(f: np.ndarray, levels_db: np.ndarray) -> np.ndarray:
    """Per-frequency amplitude giving the 1/3-octave band levels (dB SPL -> dBFS power density)."""
    lvl = np.interp(np.log2(np.clip(f, BANDS[0], BANDS[-1])), np.log2(BANDS), levels_db)
    bw = f * (2 ** (1 / 6) - 2 ** (-1 / 6))                       # 1/3-octave bandwidth at f
    psd = 10 ** ((lvl - SPL_OFFSET_DB) / 10) / np.maximum(bw, 1e-9)  # power per Hz (full-scale^2)
    out = np.sqrt(psd)
    out[(f < 16) | (f > 18000)] = 0
    return out


def diffuse_coherence(f: np.ndarray, d: float = COHERENCE_D_M) -> np.ndarray:
    return np.sinc(2 * f * d / C_SOUND)            # np.sinc(x) = sin(pi x)/(pi x); kd = 2 pi f d / c


class RoadNoise:
    """Looped binaural noise per source; the mix follows speed and cabin, ramped per block."""

    def __init__(self, fs: int = 48000, seconds_pow2: int = 19, seed: int = 7) -> None:
        self.fs = fs
        n = 2 ** seconds_pow2
        self.n = n
        f = np.fft.rfftfreq(n, 1 / fs)
        rng = np.random.default_rng(seed)
        shape = _shape(BANDS)
        gamma = diffuse_coherence(f)
        side = np.sqrt(np.maximum(1 - gamma ** 2, 0))
        # Every source at 0 dB SPL-equivalent calibration (cal applied as a gain at mix time).
        aw = a_weight_db(BANDS)
        total100 = _power_sum(np.stack(list(shape.values())), axis=0)
        self._cal0 = -float(_power_sum(total100 + aw))      # dB to add so the 100 km/h mix is 0 dB(A)
        self.loops: dict[str, np.ndarray] = {}
        for k, s in shape.items():
            amp = _band_gain_curve(f, s)                    # relative levels; calibration and speed at mix time
            # Random-phase, Gaussian-magnitude spectra make a seamless loop with the exact PSD.
            n1 = (rng.standard_normal(len(f)) + 1j * rng.standard_normal(len(f))) / np.sqrt(2)
            n2 = (rng.standard_normal(len(f)) + 1j * rng.standard_normal(len(f))) / np.sqrt(2)
            scale = amp * np.sqrt(fs * n / 2)            # rfft scaling for a one-sided PSD
            left = np.fft.irfft(scale * n1, n)
            right = np.fft.irfft(scale * (gamma * n1 + side * n2), n)
            self.loops[k] = np.stack([left, right]).astype(np.float32)
        self._pos = 0
        self._lock = threading.Lock()
        self._target = dict.fromkeys(self.loops, 0.0)
        self._gain = dict.fromkeys(self.loops, 0.0)
        self.speed_kmh = 0.0
        self.cabin = "typical"
        self.enabled = False
        self._anc: np.ndarray | None = None          # structure-borne part with road-noise cancellation on

    def set(self, *, speed_kmh: float | None = None, cabin: str | None = None, enabled: bool | None = None) -> None:
        with self._lock:
            if speed_kmh is not None:
                self.speed_kmh = float(np.clip(speed_kmh, 0, 250))
            if cabin is not None:
                if cabin not in CABINS:
                    raise ValueError(f"unknown cabin class {cabin!r}")
                self.cabin = cabin
            if enabled is not None:
                self.enabled = bool(enabled)
            v = self.speed_kmh
            for k in self.loops:
                if not self.enabled or v <= 0:
                    self._target[k] = 0.0
                else:
                    db = self._cal0 + CABINS[self.cabin] + SPEED_EXPONENT[k] * np.log10(v / REF_SPEED)
                    self._target[k] = 10 ** (db / 20)

    def set_anc(self, reduction_db: np.ndarray | None) -> None:
        """Road-noise cancellation: reduction_db (2, len(BANDS)), dB per third octave at the left and
        right ear (anc.ear_curves), applied to the structure-borne source only: the accelerometers do
        not see airborne tyre noise or wind, so nothing cancels those. None: off."""
        if reduction_db is None:
            with self._lock:
                self._anc = None
            return
        loop = self.loops["road"]
        f = np.fft.rfftfreq(self.n, 1 / self.fs)
        lf = np.log2(np.clip(f, BANDS[0], BANDS[-1]))
        out = np.empty_like(loop)
        for e in range(2):
            g = 10 ** (-np.interp(lf, np.log2(BANDS), np.asarray(reduction_db[e], dtype=float)) / 20)
            out[e] = np.fft.irfft(np.fft.rfft(loop[e]) * g, self.n)       # the loop is periodic: exact
        with self._lock:
            self._anc = out.astype(np.float32)

    @property
    def active(self) -> bool:
        return any(g > 0 for g in self._gain.values()) or any(g > 0 for g in self._target.values())

    def read(self, n: int) -> np.ndarray:
        """Next n samples (2, n) in dBFS scale."""
        with self._lock:
            target = dict(self._target)
            anc = self._anc
        idx = (self._pos + np.arange(n)) % self.n
        self._pos = (self._pos + n) % self.n
        out = np.zeros((2, n))
        a = min(1.0, n / (0.15 * self.fs))                     # ~150 ms glide on speed changes
        for k, loop in self.loops.items():
            g0 = self._gain[k]
            g1 = g0 + (target[k] - g0) * a
            if abs(g1 - target[k]) < 1e-7:
                g1 = target[k]
            self._gain[k] = g1
            if g0 == 0 and g1 == 0:
                continue
            src = anc if (k == "road" and anc is not None) else loop
            out += src[:, idx] * np.linspace(g0, g1, n, endpoint=False)
        return out
