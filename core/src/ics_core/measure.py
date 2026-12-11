"""Measurement chain: what the hub does with a microphone during calibration.

- Stimulus: exponential sine sweep [Farina2000].
- Deconvolution: regularized spectral division [Kirkeby1998], so out-of-band noise is not amplified.
- Microphone array: 6 positions around each head (ears, front/back, up/down), following the
  in-car practice of spatially averaging around the listening position [AES-TCAA].
- Per measurement: arrival time and polarity from cross-correlation with a model of the
  module's band-pass response (built from its descriptor), and an SNR estimate.

simulate_measurements() runs this exact chain against the CabinModel, so the calibration
solver sees the same kind of data it will get from real hardware.

Reference keys point to docs/references.md.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

import numpy as np

from .cabin import SPEED_OF_SOUND_M_S, AcousticsSummary, CabinModel
from .descriptor import ModuleDescriptor
from .dsp import highpass, lowpass, peaking, response
from .registry import InstalledModule
from .vehicle import Vec3, VehicleProfile

FS = 48000
REF_SENSITIVITY_DB = 90.0
# Offsets around each seat's head centre (metres): left ear, right ear, front, back, up, down.
MIC_OFFSETS: tuple[Vec3, ...] = (
    (0.0, -0.08, 0.0), (0.0, 0.08, 0.0), (0.06, 0.0, 0.0), (-0.06, 0.0, 0.0), (0.0, 0.0, 0.05), (0.0, 0.0, -0.05),
)
ARRIVAL_SEARCH_S = 0.040


@dataclass(frozen=True)
class Mic:
    seat: str
    index: int
    pos: Vec3


@dataclass
class MeasurementSet:
    fs: int
    freqs: np.ndarray                      # analysis grid (log-spaced)
    mics: list[Mic]
    H: dict[str, np.ndarray]               # slot -> (n_mics, n_freqs) complex
    arrival_s: dict[str, np.ndarray]       # slot -> (n_mics,)
    polarity: dict[str, np.ndarray]        # slot -> (n_mics,) +1 / -1
    snr_db: dict[str, np.ndarray]          # slot -> (n_mics,)
    cabin: AcousticsSummary | None = None
    notes: dict[str, object] = field(default_factory=dict)

    def seat_mics(self, seat: str) -> np.ndarray:
        return np.array([i for i, m in enumerate(self.mics) if m.seat == seat], dtype=int)


def log_grid(f_lo: float = 15.0, f_hi: float = 20000.0, per_octave: int = 48) -> np.ndarray:
    n = int(math.ceil(math.log2(f_hi / f_lo) * per_octave)) + 1
    return f_lo * 2.0 ** (np.arange(n) / per_octave)


def mic_positions(vehicle: VehicleProfile) -> list[Mic]:
    mics = []
    for seat in vehicle.seats.values():
        for i, off in enumerate(MIC_OFFSETS):
            mics.append(Mic(seat.name, i, tuple(e + o for e, o in zip(seat.ear, off))))
    return mics


def ess_sweep(f1: float, f2: float, duration: float, fs: int = FS, fade_s: float = 0.01) -> np.ndarray:
    """Exponential sine sweep [Farina2000] with short raised-cosine fades."""
    t = np.arange(int(duration * fs)) / fs
    rate = math.log(f2 / f1)
    x = np.sin(2 * math.pi * f1 * duration / rate * (np.exp(t * rate / duration) - 1))
    n_fade = int(fade_s * fs)
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, n_fade))
    x[:n_fade] *= ramp
    x[-n_fade:] *= ramp[::-1]
    return x


def deconvolve(recording: np.ndarray, sweep: np.ndarray, n_out: int, f1: float, f2: float, fs: int = FS) -> np.ndarray:
    """Impulse response by regularized division Y X* / (|X|^2 + eps(f)) [Kirkeby1998]; eps is large outside [f1, f2]."""
    n = 1 << int(math.ceil(math.log2(len(recording))))
    X = np.fft.rfft(sweep, n)
    Y = np.fft.rfft(recording, n)
    f = np.fft.rfftfreq(n, 1 / fs)
    power = np.abs(X) ** 2
    eps = np.where((f >= f1) & (f <= f2), 1e-6, 1.0) * power.max()
    return np.fft.irfft(Y * np.conj(X) / (power + eps), n)[:n_out]


def driver_model(desc: ModuleDescriptor, freqs: np.ndarray, fs: int = FS) -> np.ndarray:
    """Minimum-phase band-pass whose -6 dB points are the descriptor's band edges (2nd order each side)."""
    hp = highpass(desc.f_min_hz / 0.7598, 1 / math.sqrt(2), fs)      # Butterworth 2: -6 dB at 0.76 fc
    lp = lowpass(min(desc.f_max_hz / 1.316, 0.45 * fs), 1 / math.sqrt(2), fs)
    return response([hp, lp], freqs, fs)


def _seed(*parts: object) -> int:
    return int.from_bytes(hashlib.sha256(repr(parts).encode("utf-8")).digest()[:8], "little")


def mounting_response(slot: str, desc: ModuleDescriptor, freqs: np.ndarray, seed: int, fs: int = FS) -> np.ndarray:
    """Installation irregularities of a physical slot: panel resonance, grille and reflection lumps.

    Deterministic per slot, so the same car always measures the same way.
    """
    rng = np.random.default_rng(_seed("mount", seed, slot))
    bands = [(120, 450, 4.0, (1.5, 4.0)), (700, 3000, 3.0, (1.0, 4.0)), (3500, 11000, 3.0, (1.0, 3.0))]
    filters = []
    for lo, hi, gmax, (qlo, qhi) in bands:
        lo, hi = max(lo, desc.f_min_hz * 1.2), min(hi, desc.f_max_hz / 1.2)
        if lo >= hi:
            continue
        fc = math.exp(rng.uniform(math.log(lo), math.log(hi)))
        filters.append(peaking(fc, rng.uniform(qlo, qhi), rng.uniform(-gmax, gmax), fs))
    return response(filters, freqs, fs) if filters else np.ones(len(freqs), dtype=complex)


def module_chain(desc: ModuleDescriptor, physical_slot: str, freqs: np.ndarray, seed: int, fs: int = FS,
                 reversed_polarity: bool = False) -> np.ndarray:
    """Electrical-to-acoustic response of a mounted module (1 m free-field reference):
    band-pass, mounting irregularities, sensitivity, latency and acoustic offset."""
    return (
        driver_model(desc, freqs, fs)
        * mounting_response(physical_slot, desc, freqs, seed, fs)
        * 10 ** ((desc.sensitivity_db - REF_SENSITIVITY_DB) / 20)
        * np.exp(-2j * np.pi * freqs * (desc.latency_samples / fs + desc.acoustic_offset_mm / 1000 / SPEED_OF_SOUND_M_S))
        * (-1 if reversed_polarity else 1)
    )


def _arrival_and_polarity(H_meas: np.ndarray, model: np.ndarray, n_fft: int, fs: int) -> tuple[float, int]:
    """Direct-sound arrival: first cross-correlation peak within 6 dB of the strongest."""
    r = np.fft.irfft(H_meas * np.conj(model), n_fft)[: int(ARRIVAL_SEARCH_S * fs)]
    a = np.abs(r)
    first = int(np.argmax(a >= 0.5 * a.max()))
    window = a[first: first + int(0.001 * fs)]
    p = first + int(np.argmax(window))
    frac = 0.0
    if 0 < p < len(a) - 1:
        y0, y1, y2 = a[p - 1], a[p], a[p + 1]
        denom = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / denom if denom else 0.0
    return (p + frac) / fs, 1 if r[p] >= 0 else -1


def _snr_db(h: np.ndarray, fs: int) -> float:
    signal = np.sum(h[: int(0.05 * fs)] ** 2)
    tail = h[int(0.8 * len(h)):]
    noise = np.mean(tail ** 2) * int(0.05 * fs)
    return float(10 * np.log10(signal / max(noise, 1e-30)))


def merge_measurements(parts: list[MeasurementSet]) -> MeasurementSet:
    """Combine measurements of different modules taken with the same microphones."""
    if not parts:
        raise ValueError("nothing to merge")
    first = parts[0]
    merged = MeasurementSet(fs=first.fs, freqs=first.freqs, mics=first.mics, H={}, arrival_s={}, polarity={},
                            snr_db={}, cabin=first.cabin, notes=dict(first.notes))
    for p in parts:
        if p.fs != first.fs or len(p.mics) != len(first.mics) or not np.array_equal(p.freqs, first.freqs):
            raise ValueError("measurements use different microphones or grids")
        merged.H.update(p.H)
        merged.arrival_s.update(p.arrival_s)
        merged.polarity.update(p.polarity)
        merged.snr_db.update(p.snr_db)
    return merged


def simulate_measurements(
    vehicle: VehicleProfile,
    modules: list[InstalledModule],
    *,
    seed: int = 0,
    occupants: list[str] | None = None,
    reverse_polarity: tuple[str, ...] = (),
    swaps: dict[str, str] | None = None,
    positions: dict[str, Vec3] | None = None,
    noise_db: float = -80.0,
    sweep_s: float = 0.5,
    fs: int = FS,
) -> MeasurementSet:
    """Measure every module at every microphone through the simulated cabin.

    Faults for testing the checks: reverse_polarity (slots wired backwards) and swaps
    ({assigned slot: physical slot}, i.e. the module reported in one slot is mounted in another).
    positions: physical position per slot, overriding the profile (modules in free slots).
    """
    swaps = swaps or {}
    cabin = CabinModel(vehicle, occupants=occupants, fs=fs, seed=seed)
    n_fft, fft_freqs = cabin.n_fft, cabin.freqs
    f1, f2 = 15.0, 22000.0
    sweep = ess_sweep(f1, f2, sweep_s, fs)
    sweep_fft_n = 1 << int(math.ceil(math.log2(len(sweep) + n_fft)))
    sweep_fft = np.fft.rfft(sweep, sweep_fft_n)
    grid = log_grid()
    grid_bins = np.clip(np.round(grid / fft_freqs[1]).astype(int), 0, len(fft_freqs) - 1)
    mics = mic_positions(vehicle)
    rng = np.random.default_rng(_seed("noise", seed))

    H, arrival, polarity, snr = {}, {}, {}, {}
    for m in modules:
        desc = m.descriptor
        physical = swaps.get(m.slot, m.slot)
        src = (positions or {}).get(physical) or vehicle.slots[physical].pos
        if src is None:
            raise ValueError(f"slot {physical} has no position: pass positions= for free slots")
        model = driver_model(desc, fft_freqs, fs)
        chain = module_chain(desc, physical, fft_freqs, seed, fs, m.slot in reverse_polarity)
        rows, arr, pol, s = [], [], [], []
        for mic in mics:
            h_true = np.fft.irfft(cabin.transfer(src, mic.pos) * chain, n_fft)
            rec = np.fft.irfft(sweep_fft * np.fft.rfft(h_true, sweep_fft_n), sweep_fft_n)
            rec += rng.standard_normal(len(rec)) * 10 ** (noise_db / 20)
            h = deconvolve(rec, sweep, n_fft, f1, f2, fs)
            H_meas = np.fft.rfft(h)
            rows.append(H_meas[grid_bins])
            t, p = _arrival_and_polarity(H_meas, model, n_fft, fs)
            arr.append(t)
            pol.append(p)
            s.append(_snr_db(h, fs))
        H[m.slot] = np.array(rows, dtype=np.complex64)
        arrival[m.slot] = np.array(arr)
        polarity[m.slot] = np.array(pol)
        snr[m.slot] = np.array(s)

    return MeasurementSet(
        fs=fs, freqs=grid, mics=mics, H=H, arrival_s=arrival, polarity=polarity, snr_db=snr,
        cabin=cabin.summary(),
        notes={"seed": seed, "occupants": cabin.occupants, "reverse_polarity": list(reverse_polarity), "swaps": swaps},
    )
