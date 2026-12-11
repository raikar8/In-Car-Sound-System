"""Biquad design (RBJ cookbook [RBJ]) and frequency-response evaluation.

Linkwitz-Riley crossovers are cascaded Butterworth sections [Linkwitz1976]; the sum of an
LR low-pass and high-pass is an allpass, used for phase matching between paths.
See docs/references.md.

All biquads are normalized so a0 = 1:
    y[n] = b0 x[n] + b1 x[n-1] + b2 x[n-2] - a1 y[n-1] - a2 y[n-2]
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Biquad:
    b0: float
    b1: float
    b2: float
    a1: float
    a2: float

    def as_dict(self) -> dict[str, float]:
        return {"b0": self.b0, "b1": self.b1, "b2": self.b2, "a1": self.a1, "a2": self.a2}


def _norm(b0: float, b1: float, b2: float, a0: float, a1: float, a2: float) -> Biquad:
    return Biquad(b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def lowpass(fc: float, q: float, fs: float) -> Biquad:
    w0 = 2 * math.pi * fc / fs
    cw, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    return _norm((1 - cw) / 2, 1 - cw, (1 - cw) / 2, 1 + alpha, -2 * cw, 1 - alpha)


def highpass(fc: float, q: float, fs: float) -> Biquad:
    w0 = 2 * math.pi * fc / fs
    cw, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    return _norm((1 + cw) / 2, -(1 + cw), (1 + cw) / 2, 1 + alpha, -2 * cw, 1 - alpha)


def allpass(fc: float, q: float, fs: float) -> Biquad:
    w0 = 2 * math.pi * fc / fs
    cw, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    return _norm(1 - alpha, -2 * cw, 1 + alpha, 1 + alpha, -2 * cw, 1 - alpha)


def peaking(fc: float, q: float, gain_db: float, fs: float) -> Biquad:
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * fc / fs
    cw, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    return _norm(1 + alpha * a, -2 * cw, 1 - alpha * a, 1 + alpha / a, -2 * cw, 1 - alpha / a)


def _shelf(fc: float, gain_db: float, fs: float, high: bool, slope: float = 1.0) -> Biquad:
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * fc / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / 2 * math.sqrt((a + 1 / a) * (1 / slope - 1) + 2)
    k = 2 * math.sqrt(a) * alpha
    if high:
        return _norm(
            a * ((a + 1) + (a - 1) * cw + k), -2 * a * ((a - 1) + (a + 1) * cw), a * ((a + 1) + (a - 1) * cw - k),
            (a + 1) - (a - 1) * cw + k, 2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - k,
        )
    return _norm(
        a * ((a + 1) - (a - 1) * cw + k), 2 * a * ((a - 1) - (a + 1) * cw), a * ((a + 1) - (a - 1) * cw - k),
        (a + 1) + (a - 1) * cw + k, -2 * ((a - 1) + (a + 1) * cw), (a + 1) + (a - 1) * cw - k,
    )


def low_shelf(fc: float, gain_db: float, fs: float) -> Biquad:
    return _shelf(fc, gain_db, fs, high=False)


def high_shelf(fc: float, gain_db: float, fs: float) -> Biquad:
    return _shelf(fc, gain_db, fs, high=True)


def butterworth_qs(order: int) -> list[float]:
    """Q of each 2nd-order section of an even-order Butterworth filter."""
    if order < 2 or order % 2:
        raise ValueError("Butterworth order must be even and >= 2")
    return [1 / (2 * math.cos((2 * k - 1) * math.pi / (2 * order))) for k in range(1, order // 2 + 1)]


def linkwitz_riley(kind: str, fc: float, order: int, fs: float) -> list[Biquad]:
    """LR of order 4 or 8: two cascaded Butterworth filters of half the order (outputs in phase)."""
    if order not in (4, 8):
        raise ValueError("only LR4 and LR8 are supported (LR2 needs polarity inversion)")
    design = lowpass if kind == "lp" else highpass
    qs = butterworth_qs(order // 2) * 2
    return [design(fc, q, fs) for q in qs]


def lr_allpass(fc: float, order: int, fs: float) -> list[Biquad]:
    """Allpass equal to LP + HP of an LR crossover of this order: B(-s)/B(s) of the half-order Butterworth.

    Added to the paths that do not pass through a crossover so that every path into a sum
    carries the same phase, which keeps multi-way and bass-managed sums flat.
    """
    if order not in (4, 8):
        raise ValueError("only LR4 and LR8 are supported")
    return [allpass(fc, q, fs) for q in butterworth_qs(order // 2)]


def crossover_biquads(kind: str, fc: float, order: int, fs: float) -> list[Biquad]:
    """kind: 'lp' | 'hp' (Linkwitz-Riley) or 'ap' (matching LR allpass)."""
    if kind == "ap":
        return lr_allpass(fc, order, fs)
    return linkwitz_riley(kind, fc, order, fs)


def response(biquads: list[Biquad], freqs: np.ndarray, fs: float) -> np.ndarray:
    """Complex frequency response of cascaded biquads at the given frequencies (Hz)."""
    z1 = np.exp(-1j * 2 * np.pi * np.asarray(freqs, dtype=float) / fs)
    z2 = z1 * z1
    h = np.ones_like(z1)
    for bq in biquads:
        h *= (bq.b0 + bq.b1 * z1 + bq.b2 * z2) / (1 + bq.a1 * z1 + bq.a2 * z2)
    return h


def biquad_from_dict(d: dict[str, float]) -> Biquad:
    return Biquad(d["b0"], d["b1"], d["b2"], d["a1"], d["a2"])
