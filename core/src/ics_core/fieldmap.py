"""Spatial sound-pressure maps: how loud each band is everywhere in a horizontal slice of the cabin.

Uses the same physics as the cabin model (cabin.py), evaluated for many points at once:
- below ~250 Hz, the cabin's modes (standing waves), which give the loud zones and the near-silent
  nodes that make one seat boom while another has no bass [Morse1968], [Kuttruff2016];
- above, the direct sound and mirror-image reflections [AllenBerkley1979], plus the diffuse
  reverberant energy, which is the same everywhere [Kuttruff2016];
- the two blended with the same crossfade the model uses.

A band's power is the mean over several frequencies inside it, which is what a 1/3-octave
analyzer would show and also smooths the fine interference pattern at high frequencies that a
5 cm grid could not resolve anyway.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .cabin import SPEED_OF_SOUND_M_S, CabinModel
from .materials import OCTAVE_BANDS_HZ

FREQS_PER_BAND = 7


def band_freqs(centre_hz: float, n: int = FREQS_PER_BAND) -> np.ndarray:
    """n log-spaced frequencies across a 1/3-octave band."""
    return centre_hz * 2.0 ** np.linspace(-1 / 6, 1 / 6, n + 2)[1:-1]


def grid(cabin: CabinModel, z: float, step_m: float = 0.05, margin_m: float = 0.04) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points (P, 3) on a horizontal plane at height z, and the x and y axes of the grid."""
    xs = np.arange(cabin.lo[0] + margin_m, cabin.hi[0] - margin_m + 1e-9, step_m)
    ys = np.arange(cabin.lo[1] + margin_m, cabin.hi[1] - margin_m + 1e-9, step_m)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    pts = np.stack([X.ravel(), Y.ravel(), np.full(X.size, z)], axis=1)
    return pts, xs, ys


def green(cabin: CabinModel, src: np.ndarray, pts: np.ndarray, freqs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coherent transfer (P, F) from a point source to every point, and the diffuse power (F,)
    that adds incoherently. Same normalisation as CabinModel.transfer (1/r at 1 m)."""
    src = np.asarray(src, dtype=float)
    c = SPEED_OF_SOUND_M_S
    omega = 2 * np.pi * freqs
    w_lf = np.interp(freqs, cabin.freqs, cabin._w_lf)

    # Modes (only where they contribute).
    lf = np.zeros((len(pts), len(freqs)), dtype=complex)
    use = w_lf > 1e-4
    if use.any():
        m = cabin._modes
        k = omega[use] / c
        psi_s = np.prod(np.cos(np.pi * m["n"] * ((src - cabin.lo) / cabin.dims)), axis=1)           # (M,)
        rel = (pts - cabin.lo) / cabin.dims                                                        # (P, 3)
        psi_p = np.prod(np.cos(np.pi * m["n"][None] * rel[:, None, :]), axis=2)                   # (P, M)
        den = m["k"][:, None] ** 2 - k[None, :] ** 2 + 2j * k[None, :] * m["kappa"][:, None]       # (M, F)
        lf[:, use] = 4 * np.pi / cabin.volume * ((psi_p * (psi_s / m["lam"])[None]) @ (1 / den))

    # Direct sound and reflections.
    pos, counts = cabin._images(src)                                                               # (K, 3), (K, 6)
    log_beta = np.stack([np.interp(freqs, cabin.freqs, row) for row in cabin._log_beta])           # (6, F)
    obj = np.interp(freqs, cabin.freqs, cabin._object_m)                                           # (F,)
    r = np.maximum(np.linalg.norm(pos[:, None, :] - pts[None, :, :], axis=2), 0.05)               # (K, P)
    excess = r - r.min(axis=0, keepdims=True)
    amp = np.exp((counts @ log_beta)[:, None, :] - 0.5 * excess[:, :, None] * obj[None, None, :]) / r[:, :, None]
    early = np.sum(amp * np.exp(-1j * omega[None, None, :] * r[:, :, None] / c), axis=0)          # (P, F)

    # Diffuse field: energy density after the last image arrival, independent of position.
    t0 = float(r.max()) / c
    room_constant = cabin.surface * cabin.mean_alpha_bands / (1 - cabin.mean_alpha_bands)
    oct_log = np.log2(np.asarray(OCTAVE_BANDS_HZ, dtype=float))
    t60 = np.interp(np.log2(freqs), oct_log, cabin.t60_bands)
    rc = np.interp(np.log2(freqs), oct_log, room_constant)
    diffuse = 16 * math.pi / rc * np.exp(-13.82 * t0 / t60)

    coherent = w_lf[None] * lf + (1 - w_lf[None]) * early
    return coherent, (1 - w_lf) ** 2 * diffuse


def band_map(cabin: CabinModel, sources: dict[str, np.ndarray], feeds: list[dict[str, np.ndarray]],
             pts: np.ndarray, freqs: np.ndarray, greens: dict[str, tuple[np.ndarray, np.ndarray]] | None = None) -> np.ndarray:
    """Band power at every point.

    sources: slot -> position; feeds: one dict per mutually uncorrelated input channel,
    slot -> complex drive (F,) including the module's own response; greens: optional cache.
    """
    power = np.zeros(len(pts))
    for feed in feeds:
        p = np.zeros((len(pts), len(freqs)), dtype=complex)
        diffuse = np.zeros(len(freqs))
        for slot, drive in feed.items():
            g, d = greens[slot] if greens and slot in greens else green(cabin, sources[slot], pts, freqs)
            p += g * drive[None]
            diffuse += d * np.abs(drive) ** 2
        power += np.mean(np.abs(p) ** 2 + diffuse[None], axis=1)
    return power


def summarize(power: np.ndarray, xs: np.ndarray, ys: np.ndarray, ears: dict[str, Any]) -> dict[str, Any]:
    """dB relative to the spatial average, plus the values at each seat's ears."""
    ref = float(np.mean(power)) or 1e-20
    db = 10 * np.log10(np.maximum(power, 1e-20) / ref)
    grid_db = db.reshape(len(xs), len(ys))
    seats = {}
    for name, (x, y) in ears.items():
        i = int(np.argmin(np.abs(xs - x)))
        j = int(np.argmin(np.abs(ys - y)))
        seats[name] = round(float(grid_db[i, j]), 2)
    return {"xs": [round(float(v), 3) for v in xs], "ys": [round(float(v), 3) for v in ys],
            "db": [[round(float(v), 1) for v in row] for row in grid_db],
            "spreadDb": round(float(np.percentile(db, 95) - np.percentile(db, 5)), 1), "seats": seats}
