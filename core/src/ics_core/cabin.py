"""Cabin acoustic model: transfer function from a point source to a point receiver.

Hybrid model, the usual split in room acoustics simulation:

- Low frequencies (< ~250 Hz): modal sum for a box [Kuttruff2016], [Morse1968]. The
  (0,0,0) mode gives the sealed-cabin pressure gain (12 dB/oct, 6 dB/oct below the leak
  corner); the other modes give the boomy peaks and dips of the modal region. Each mode is
  damped according to the reverberation time at its frequency.
- High frequencies: image-source method for direct sound and early reflections
  [AllenBerkley1979], with a frequency-dependent reflection factor per wall from its
  materials, plus a statistical diffuse tail whose level and decay follow from the cabin's
  absorption (Eyring reverberation time [Eyring1930], diffuse-field energy [Kuttruff2016]);
  image sources plus a diffuse tail as in [Lehmann2008].
- The two are cross-faded in a band around 120-250 Hz (the transition or "Schroeder"
  region [Schroeder1996]).

See docs/references.md for the full citations.

Output is normalized so a free-field source at 1 m gives |H| = 1 (0 dB).
Coordinate convention: x forward, y right, z up. Walls: rear/front = x min/max,
left/right = y min/max, floor/ceiling = z min/max.
"""

from __future__ import annotations

import hashlib
import itertools
import math
from dataclasses import dataclass

import numpy as np

from .materials import OCCUPANT_AREA_M2, OCTAVE_BANDS_HZ, SEAT_AREA_M2, band_curve, resolve_surface
from .vehicle import Vec3, VehicleProfile

SPEED_OF_SOUND_M_S = 343.0
WALLS = ("rear", "front", "left", "right", "floor", "ceiling")


@dataclass(frozen=True)
class AcousticsSummary:
    volume_m3: float
    surface_m2: float
    bands_hz: tuple[float, ...]
    mean_alpha: tuple[float, ...]
    t60_s: tuple[float, ...]
    critical_distance_m: tuple[float, ...]
    first_modes: tuple[tuple[float, tuple[int, int, int]], ...]


def _seed_for(*parts: object) -> int:
    digest = hashlib.sha256(repr(parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little")


class CabinModel:
    def __init__(
        self,
        vehicle: VehicleProfile,
        *,
        occupants: list[str] | None = None,
        fs: int = 48000,
        n_fft: int = 16384,
        image_order: int = 2,
        crossfade_hz: tuple[float, float] = (120.0, 250.0),
        modal_max_hz: float = 420.0,
        seed: int = 0,
    ) -> None:
        if not vehicle.cabin:
            raise ValueError(f"vehicle '{vehicle.id}' has no cabin section; cannot simulate acoustics")
        cab = vehicle.cabin
        self.fs, self.n_fft, self.seed = fs, n_fft, seed
        self.image_order = image_order
        self.crossfade_hz = crossfade_hz
        self.lo = np.asarray(cab["boxMin"], dtype=float)
        self.hi = np.asarray(cab["boxMax"], dtype=float)
        self.dims = self.hi - self.lo
        lx, ly, lz = self.dims
        self.volume = float(lx * ly * lz)
        self.wall_area = {"rear": ly * lz, "front": ly * lz, "left": lx * lz, "right": lx * lz,
                          "floor": lx * ly, "ceiling": lx * ly}
        self.surface = float(sum(self.wall_area.values()))

        extra = cab.get("materials")
        self.wall_alpha_bands = {w: resolve_surface(cab["surfaces"][w], extra) for w in WALLS}
        seat_bands = np.asarray(SEAT_AREA_M2[cab.get("seatMaterial", "cloth")]) * len(vehicle.seats)
        occ = cab.get("occupants", []) if occupants is None else occupants
        self.occupants = list(occ)
        occ_bands = np.asarray(OCCUPANT_AREA_M2) * len(occ)
        wall_bands = sum(np.asarray(self.wall_alpha_bands[w]) * self.wall_area[w] for w in WALLS)
        self.absorption_bands = wall_bands + seat_bands + occ_bands            # m^2 Sabine
        # Seats and people sit in the volume and block reflection paths. Treated like air
        # absorption in Sabine's formula (A = 4 m V): an energy loss per metre of extra path.
        self.object_m_bands = (seat_bands + occ_bands) / (4 * self.volume)
        self.mean_alpha_bands = np.clip(self.absorption_bands / self.surface, 0.01, 0.95)
        # Eyring: better than Sabine for small, well-damped rooms such as car cabins.
        self.t60_bands = 0.161 * self.volume / (-self.surface * np.log(1 - self.mean_alpha_bands))
        self.leak_corner_hz = float(cab.get("leakCornerHz", 16.0))

        self.freqs = np.fft.rfftfreq(n_fft, 1 / fs)
        self._omega = 2 * np.pi * self.freqs
        self._log_beta = np.stack([
            0.5 * np.log(1 - np.clip(band_curve(self.wall_alpha_bands[w], self.freqs), 0, 0.99)) for w in WALLS
        ])
        self._object_m = band_curve(tuple(self.object_m_bands), self.freqs)
        self._modes = self._enumerate_modes(modal_max_hz)
        f1, f2 = crossfade_hz
        x = np.clip((np.log(np.maximum(self.freqs, 1e-9)) - math.log(f1)) / math.log(f2 / f1), 0, 1)
        self._w_lf = np.cos(0.5 * np.pi * x) ** 2
        self._lf_bins = np.nonzero((self.freqs > 0) & (self.freqs <= f2))[0]

    # ---- summary ---------------------------------------------------------------------

    def t60(self, freqs: np.ndarray) -> np.ndarray:
        return band_curve(tuple(self.t60_bands), freqs)

    def summary(self) -> AcousticsSummary:
        room_constant = self.surface * self.mean_alpha_bands / (1 - self.mean_alpha_bands)
        modes = sorted(zip(self._modes["f"], map(tuple, self._modes["n"])))
        return AcousticsSummary(
            volume_m3=round(self.volume, 2),
            surface_m2=round(self.surface, 2),
            bands_hz=tuple(OCTAVE_BANDS_HZ),
            mean_alpha=tuple(np.round(self.mean_alpha_bands, 3)),
            t60_s=tuple(np.round(self.t60_bands, 3)),
            critical_distance_m=tuple(np.round(np.sqrt(room_constant / (16 * np.pi)), 2)),
            first_modes=tuple((round(float(f), 1), tuple(int(v) for v in n)) for f, n in modes[1:7]),
        )

    # ---- low frequencies: modal sum ---------------------------------------------------

    def _enumerate_modes(self, f_max: float) -> dict[str, np.ndarray]:
        c = SPEED_OF_SOUND_M_S
        limits = [int(2 * d * f_max / c) + 1 for d in self.dims]
        rows = []
        for n in itertools.product(*(range(m + 1) for m in limits)):
            f = c / 2 * math.sqrt(sum((ni / d) ** 2 for ni, d in zip(n, self.dims)))
            if f <= f_max:
                rows.append((n, f))
        n_arr = np.array([r[0] for r in rows], dtype=float)
        f_arr = np.array([r[1] for r in rows])
        lam = np.prod(np.where(n_arr == 0, 1.0, 0.5), axis=1)
        delta = 6.91 / self.t60(np.maximum(f_arr, 1.0))
        kappa = delta / c
        zero = np.all(n_arr == 0, axis=1)
        kappa[zero] = math.pi * self.leak_corner_hz / c   # air leakage dominates the (0,0,0) mode
        return {"n": n_arr, "f": f_arr, "k": 2 * np.pi * f_arr / c, "lam": lam, "kappa": kappa}

    def _psi(self, p: np.ndarray) -> np.ndarray:
        rel = (p - self.lo) / self.dims
        return np.prod(np.cos(np.pi * self._modes["n"] * rel), axis=1)

    def _modal(self, src: np.ndarray, rcv: np.ndarray) -> np.ndarray:
        m = self._modes
        k = self._omega[self._lf_bins] / SPEED_OF_SOUND_M_S
        num = self._psi(src) * self._psi(rcv) / m["lam"]
        den = m["k"][:, None] ** 2 - k[None, :] ** 2 + 2j * k[None, :] * m["kappa"][:, None]
        out = np.zeros(len(self.freqs), dtype=complex)
        out[self._lf_bins] = 4 * np.pi / self.volume * np.sum(num[:, None] / den, axis=0)
        return out

    # ---- high frequencies: image sources + diffuse tail ---------------------------------

    def _images(self, src: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Image positions (K, 3) and reflection counts per wall (K, 6), order <= image_order."""
        n = self.image_order
        per_dim = []
        for d in range(3):
            x, length = src[d] - self.lo[d], self.dims[d]
            opts = []
            for q in (0, 1):
                for m in range(-n, n + 1):
                    if q == 0:
                        lo_c, hi_c = abs(m), abs(m)
                    elif m >= 1:
                        lo_c, hi_c = m - 1, m
                    else:
                        lo_c, hi_c = 1 - m, -m
                    if lo_c + hi_c <= n:
                        opts.append(((1 - 2 * q) * x + 2 * m * length + self.lo[d], lo_c, hi_c))
            per_dim.append(opts)
        pos, counts = [], []
        for (xx, a, b), (yy, c, d), (zz, e, f) in itertools.product(*per_dim):
            if a + b + c + d + e + f <= n:
                pos.append((xx, yy, zz))
                counts.append((a, b, c, d, e, f))
        return np.array(pos), np.array(counts, dtype=float)

    def _geometric(self, src: np.ndarray, rcv: np.ndarray) -> np.ndarray:
        c = SPEED_OF_SOUND_M_S
        pos, counts = self._images(src)
        r = np.maximum(np.linalg.norm(pos - rcv, axis=1), 0.05)
        excess = r - r.min()
        # Amplitude: wall reflection loss, object loss and 1/r. Delay: the bins are evenly spaced,
        # so e^{-j w_k tau} is a geometric series, built with a cumulative product (much
        # faster than a complex exponential per bin).
        amp = np.exp(counts @ self._log_beta - 0.5 * np.outer(excess, self._object_m)) / r[:, None]
        step = np.exp(-1j * self._omega[1] * r / c)
        phasor = np.empty(amp.shape, dtype=complex)
        phasor[:, 0] = 1.0
        phasor[:, 1:] = step[:, None]
        np.cumprod(phasor, axis=1, out=phasor)
        early = np.sum(amp * phasor, axis=0)
        return early + self._tail(src, rcv, float(np.max(r)) / c)

    def _tail(self, src: np.ndarray, rcv: np.ndarray, t0: float) -> np.ndarray:
        """Diffuse late reverberation from t0: decaying noise, one envelope per octave band."""
        fs, n = self.fs, self.n_fft
        rng = np.random.default_rng(_seed_for(self.seed, np.round(src, 3).tolist(), np.round(rcv, 3).tolist()))
        noise = rng.standard_normal(n)
        start = int(t0 * fs) + 1
        # Every frequency decays with its own T60: white noise is shaped in a short-time Fourier
        # transform by exp(-6.91 (t - t0) / T60(f)). Blending octave-band envelopes instead (the
        # earlier approach) let the slower neighbour dominate the late decay, so a T20 measured on
        # the impulse response read up to ~25% long where T60 changes fast [ISO3382], [Schroeder1965].
        from scipy.signal import istft, stft
        nper, hop = 1024, 256
        fk, tk, z = stft(noise, fs, nperseg=nper, noverlap=nper - hop)
        t60 = self.t60(np.maximum(fk, 1.0))
        alpha = band_curve(tuple(self.mean_alpha_bands), np.maximum(fk, 1.0))
        room_constant = self.surface * alpha / (1 - alpha)
        target = 16 * np.pi / room_constant * np.exp(-13.82 * t0 / t60)          # energy per bin
        # White noise of unit variance: the expected |rfft|^2 of noise * g(t) is sum(g^2).
        r = np.exp(-13.82 / (fs * t60))
        m = n - start
        amp = np.sqrt(target * (1 - r) / (1 - r ** m))
        env = np.exp(-6.91 * np.maximum(tk[None, :] - t0, 0.0) / t60[:, None])
        _, y = istft(z * amp[:, None] * env, fs, nperseg=nper, noverlap=nper - hop)
        y = y[:n] if len(y) >= n else np.pad(y, (0, n - len(y)))
        y[:start] = 0.0
        out = np.fft.rfft(y)
        return out

    # ---- public ------------------------------------------------------------------------

    def transfer(self, src: Vec3, rcv: Vec3) -> np.ndarray:
        """Complex transfer function on the rfft grid (len n_fft//2 + 1)."""
        s, r = np.asarray(src, dtype=float), np.asarray(rcv, dtype=float)
        lf = self._modal(s, r)
        hf = self._geometric(s, r)
        return self._w_lf * lf + (1 - self._w_lf) * hf
