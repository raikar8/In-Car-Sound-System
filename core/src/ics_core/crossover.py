"""Crossover planning between adjacent tiers of a speaker group.

Linkwitz-Riley alignments [Linkwitz1976]; crossover points chosen inside the overlap of both
drivers' usable bands, as in multi-way loudspeaker practice [Toole2018], [D'Appolito1998].
See docs/references.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from .registry import InstalledModule

# LR4 needs clean response beyond fc on both sides; ask for half an octave of margin.
MARGIN = math.sqrt(2.0)

Status = Literal["ok", "narrow", "gap"]


@dataclass(frozen=True)
class Tier:
    """Modules of the same kind within one group; they play in parallel."""

    kind: str
    modules: tuple[InstalledModule, ...]

    @property
    def f_min_hz(self) -> float:
        return max(m.f_min_hz for m in self.modules)

    @property
    def f_max_hz(self) -> float:
        return min(m.f_max_hz for m in self.modules)

    @property
    def hp_min_hz(self) -> float:
        return max(m.hp_min_hz for m in self.modules)

    @property
    def lp_max_hz(self) -> float | None:
        limits = [m.lp_max_hz for m in self.modules if m.lp_max_hz is not None]
        return min(limits) if limits else None

    @property
    def low_edge_hz(self) -> float:
        """Lowest frequency this tier may be crossed at, from below."""
        return max(self.hp_min_hz, self.f_min_hz)

    @property
    def high_edge_hz(self) -> float:
        """Highest frequency this tier may be crossed at, from above."""
        return min(self.f_max_hz, self.lp_max_hz) if self.lp_max_hz else self.f_max_hz

    @property
    def center_hz(self) -> float:
        return math.sqrt(self.f_min_hz * self.f_max_hz)


@dataclass(frozen=True)
class Crossover:
    lower: str
    upper: str
    fc_hz: float
    order: int
    status: Status


def plan_crossover(low: Tier, high: Tier) -> Crossover:
    """Choose fc and slope between a lower and a higher tier.

    1. Preferred window [low_edge(high) * margin, high_edge(low) / margin] -> LR4 at its geometric centre.
    2. Overlap but no window -> LR8 at the overlap's geometric centre ("narrow").
    3. No overlap -> LR4 at the gap's geometric centre ("gap": a hole in the response).
    fc is never below the upper tier's hpMinHz, so the hub cannot under-protect a driver.
    """
    lo_edge = high.low_edge_hz
    hi_edge = low.high_edge_hz

    w_lo, w_hi = lo_edge * MARGIN, hi_edge / MARGIN
    if w_lo <= w_hi:
        fc, order, status = math.sqrt(w_lo * w_hi), 4, "ok"
    elif lo_edge <= hi_edge:
        fc, order, status = math.sqrt(lo_edge * hi_edge), 8, "narrow"
    else:
        fc, order, status = math.sqrt(lo_edge * hi_edge), 4, "gap"

    fc = max(fc, high.hp_min_hz)
    return Crossover(lower=low.kind, upper=high.kind, fc_hz=round(fc, 1), order=order, status=status)
