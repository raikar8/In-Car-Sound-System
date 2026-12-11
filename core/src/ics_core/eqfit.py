"""Response smoothing, spatial averaging and parametric EQ fitting.

Principles (see docs/references.md):
- Average power over several microphone positions around each head before fitting, never a
  single point [Elliott1989], [AES-TCAA].
- Smooth with a frequency-dependent width: narrow in the modal region, ~1/3 octave at high
  frequencies, in the spirit of [Hatziantoniou2000].
- Prefer cuts. Boost only broad dips that are consistent across microphone positions; narrow
  or position-dependent dips are usually cancellations (non-minimum-phase) and cannot be
  filled with EQ [REW-MinPhase], [Toole2018].
- Peaking filters from the RBJ cookbook [RBJ].
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .dsp import high_shelf, low_shelf, peaking, response


@dataclass(frozen=True)
class Peq:
    fc_hz: float
    q: float
    gain_db: float
    kind: str = "peak"   # peak | lowshelf | highshelf  (shelves: RBJ, slope S = 1; q unused)

    def biquad(self, fs: int):
        if self.kind == "lowshelf":
            return low_shelf(self.fc_hz, self.gain_db, fs)
        if self.kind == "highshelf":
            return high_shelf(self.fc_hz, self.gain_db, fs)
        return peaking(self.fc_hz, self.q, self.gain_db, fs)


@dataclass(frozen=True)
class FitLimits:
    max_filters: int = 8
    max_boost_db: float = 3.0
    max_cut_db: float = 12.0
    q_min: float = 0.5
    q_max_low: float = 8.0          # below 400 Hz (cabin modes)
    q_max_high: float = 3.0         # above 400 Hz: high-Q EQ there is not position-robust
    boost_min_width_oct: float = 1 / 3
    boost_max_spatial_std_db: float = 3.0
    stop_db: float = 1.0


def smoothing_width_oct(f: np.ndarray) -> np.ndarray:
    """1/12 octave below 200 Hz rising to 1/3 octave above 3 kHz (log-interpolated)."""
    x = np.clip((np.log2(f) - math.log2(200)) / (math.log2(3000) - math.log2(200)), 0, 1)
    return 2 ** ((1 - x) * math.log2(1 / 12) + x * math.log2(1 / 3))


def smooth_power(freqs: np.ndarray, power: np.ndarray, width_oct: np.ndarray | float | None = None) -> np.ndarray:
    """Fractional-octave power smoothing on a log-spaced grid; power may be (..., F)."""
    per_oct = 1 / math.log2(freqs[1] / freqs[0])
    widths = smoothing_width_oct(freqs) if width_oct is None else np.broadcast_to(width_oct, freqs.shape)
    half = np.maximum(np.round(widths * per_oct / 2).astype(int), 0)
    power = np.asarray(power, dtype=float)
    csum = np.concatenate([np.zeros(power.shape[:-1] + (1,)), np.cumsum(power, axis=-1)], axis=-1)
    n = power.shape[-1]
    lo = np.clip(np.arange(n) - half, 0, n - 1)
    hi = np.clip(np.arange(n) + half, 0, n - 1)
    return (csum[..., hi + 1] - csum[..., lo]) / (hi - lo + 1)


def db(power: np.ndarray) -> np.ndarray:
    return 10 * np.log10(np.maximum(power, 1e-20))


def peq_db(filters: list[Peq] | tuple[Peq, ...], freqs: np.ndarray, fs: int) -> np.ndarray:
    if not filters:
        return np.zeros(len(freqs))
    return 20 * np.log10(np.abs(response([p.biquad(fs) for p in filters], freqs, fs)))


def _q_from_width(width_oct: float) -> float:
    n = 2 ** max(width_oct, 1e-3)
    return math.sqrt(n) / (n - 1)


def _feature(resid: np.ndarray, idx: int, mask: np.ndarray, per_oct: float) -> float:
    """Width in octaves of the region around idx where |resid| exceeds half its value there."""
    level = abs(resid[idx]) / 2
    sign = np.sign(resid[idx])
    lo = idx
    while lo > 0 and mask[lo - 1] and sign * resid[lo - 1] > level:
        lo -= 1
    hi = idx
    while hi < len(resid) - 1 and mask[hi + 1] and sign * resid[hi + 1] > level:
        hi += 1
    return (hi - lo + 1) / per_oct


def fit_peq(
    freqs: np.ndarray,
    error_db: np.ndarray,
    band: tuple[float, float],
    fs: int,
    *,
    spatial_std_db: np.ndarray | None = None,
    limits: FitLimits = FitLimits(),
) -> list[Peq]:
    """Greedy parametric EQ fit: correct the largest feature, refine it, repeat.

    error_db = measured - target (the mean over the band is ignored: level is set separately).
    """
    mask = (freqs >= band[0]) & (freqs <= band[1])
    if mask.sum() < 4:
        return []
    per_oct = 1 / math.log2(freqs[1] / freqs[0])
    std = np.zeros_like(error_db) if spatial_std_db is None else spatial_std_db
    filters: list[Peq] = []
    eq = np.zeros_like(error_db)
    blocked = np.zeros_like(mask)

    def residual(eq_curve: np.ndarray) -> np.ndarray:
        r = error_db + eq_curve
        return r - r[mask].mean()

    def cost(eq_curve: np.ndarray) -> float:
        return float(np.sqrt(np.mean(residual(eq_curve)[mask] ** 2)))

    # Broad trends first (cabin gain at the bottom, tilt at the top): one shelf at each end,
    # the way a tuner would, instead of spending several peaking filters on a slope.
    for shelf in _fit_shelves(freqs, band, fs, eq, cost, limits):
        filters.append(shelf)
        eq = eq + peq_db([shelf], freqs, fs)

    while len(filters) < limits.max_filters:
        resid = residual(eq)
        candidates = []
        peak = int(np.flatnonzero(mask)[np.argmax(resid[mask])])
        if resid[peak] > limits.stop_db:
            candidates.append((resid[peak] * _feature(resid, peak, mask, per_oct), peak))
        allowed = mask & ~blocked
        if limits.max_boost_db > 0 and allowed.any():
            dip = int(np.flatnonzero(allowed)[np.argmin(resid[allowed])])
            if resid[dip] < -limits.stop_db:
                width = _feature(resid, dip, mask, per_oct)
                if width >= limits.boost_min_width_oct and std[dip] <= limits.boost_max_spatial_std_db:
                    candidates.append((0.5 * -resid[dip] * width, dip))
                else:
                    blocked |= np.abs(np.log2(freqs / freqs[dip])) < max(width, 1 / 12)  # leave this dip alone
        if not candidates:
            break
        _, idx = max(candidates)
        q_cap = limits.q_max_low if freqs[idx] < 400 else limits.q_max_high
        width = _feature(resid, idx, mask, per_oct)
        start = Peq(
            fc_hz=float(freqs[idx]),
            q=float(np.clip(_q_from_width(width), limits.q_min, q_cap)),
            gain_db=float(np.clip(-resid[idx], -limits.max_cut_db, limits.max_boost_db)),
        )
        best = _refine(start, eq, freqs, fs, cost, limits, q_cap, band)
        new_eq = eq + peq_db([best], freqs, fs)
        if cost(eq) - cost(new_eq) < 0.05:
            break
        filters.append(best)
        eq = new_eq

    return _limit_total_boost(filters, freqs, fs, mask, limits.max_boost_db)


def _fit_shelves(freqs, band, fs, eq, cost, limits: FitLimits, min_gain_db: float = 0.3) -> list[Peq]:
    """Grid search for a low shelf (bands reaching below 150 Hz) and a high shelf (above 4 kHz)."""
    found = []
    specs = []
    if band[0] < 150:
        specs.append(("lowshelf", band[0] * 1.2, min(band[1], 250.0), (-15.0, limits.max_boost_db)))
    if band[1] > 4000:
        specs.append(("highshelf", max(band[0], 2000.0), band[1] / 1.5, (-8.0, limits.max_boost_db)))
    current = eq
    for kind, f_lo, f_hi, (g_lo, g_hi) in specs:
        if f_lo >= f_hi:
            continue
        base = cost(current)
        best, best_cost = None, base
        for fc in np.geomspace(f_lo, f_hi, 10):
            for g in np.arange(g_lo, g_hi + 1e-9, 0.5):
                if abs(g) < 0.25:
                    continue
                cand = Peq(float(fc), 0.707, float(g), kind)
                c = cost(current + peq_db([cand], freqs, fs))
                if c < best_cost:
                    best, best_cost = cand, c
        if best is not None and base - best_cost >= min_gain_db:
            found.append(best)
            current = current + peq_db([best], freqs, fs)
    return found


def _refine(p: Peq, eq: np.ndarray, freqs, fs, cost, limits: FitLimits, q_cap: float, band) -> Peq:
    """Coordinate search on centre frequency, Q and gain."""
    best, best_cost = p, cost(eq + peq_db([p], freqs, fs))
    for _ in range(3):
        improved = False
        for fc_mul, q_mul, g_mul in (
            (2 ** (1 / 24), 1, 1), (2 ** (-1 / 24), 1, 1),
            (1, 1.25, 1), (1, 0.8, 1),
            (1, 1, 1.15), (1, 1, 0.85),
        ):
            fc = float(np.clip(best.fc_hz * fc_mul, band[0], band[1]))
            # The Q limit follows the band's current frequency: a band that starts below 400 Hz
            # and slides above it must also obey the narrower high-frequency limit.
            cap = min(q_cap, limits.q_max_low if fc < 400 else limits.q_max_high)
            cand = Peq(
                fc_hz=fc,
                q=float(np.clip(best.q * q_mul, limits.q_min, cap)),
                gain_db=float(np.clip(best.gain_db * g_mul, -limits.max_cut_db, limits.max_boost_db)),
            )
            c = cost(eq + peq_db([cand], freqs, fs))
            if c < best_cost - 1e-4:
                best, best_cost, improved = cand, c, True
        if not improved:
            break
    return best


def _limit_total_boost(filters: list[Peq], freqs, fs, mask, max_boost_db: float) -> list[Peq]:
    """Scale boosts down if overlapping filters add up to more than max_boost_db."""
    for _ in range(10):
        total = peq_db(filters, freqs, fs)[mask]
        peak = total.max() if total.size else 0.0
        if peak <= max_boost_db + 1e-6:
            break
        scale = max_boost_db / peak
        filters = [Peq(f.fc_hz, f.q, f.gain_db * scale, f.kind) if f.gain_db > 0 else f for f in filters]
    return filters
