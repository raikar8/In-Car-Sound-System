"""Virtual bass: low notes a small speaker cannot play, heard through their harmonics.

Small door speakers roll off below ~80-120 Hz, and pushing them harder only reaches the excursion
limit sooner. The ear, however, hears the pitch of a harmonic series even when its fundamental
is missing ("missing fundamental"), so a bass note can be suggested by its 2nd-4th harmonics,
which the speaker can play [LarsenAarts2002], [LarsenAarts2004]. Production systems of this
kind run in TVs, phones and small car systems.

Per virtual channel whose speakers cannot reach the bass (no subwoofer, no woofer below
COVERED_HZ on that channel):

1. The band below the speakers' low limit fc is taken out (4th-order low-pass at fc).
2. A nonlinear device makes harmonics: the band is normalized by its envelope, and Chebyshev
   polynomials T2, T3, T4 of the normalized signal give exactly the 2nd, 3rd and 4th harmonic of
   a sine; multiplied back by the envelope, the harmonics follow the note's level.
3. The harmonics are band-passed to fc .. 4 fc (removes DC and everything below the speaker's
   range) and added to the channel at `level_db` relative to the original note.

The original signal is not changed (the speaker's own high-pass removes what it cannot play), so
virtual bass off is bit-transparent, and a channel that a subwoofer covers is never touched.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.signal import butter

from .fastfilt import sosfilt_rows

COVERED_HZ = 60.0                       # a channel that reaches this low needs no virtual bass
HARMONICS = (1.0, 0.6, 0.35)            # weights of T2, T3, T4: falling about 4-5 dB per harmonic
ENV_HZ = 20.0                           # envelope smoother


def channel_cutoffs(graph: dict[str, Any]) -> dict[str, float]:
    """Per virtual channel: the lowest frequency any speaker on it can play (module fMin)."""
    from ..sim import channel_to_outputs

    by_id = {o["id"]: o for o in graph["outputs"]}
    out = {}
    for ch in graph["virtualChannels"]:
        reached = channel_to_outputs(graph, ch, np.array([100.0, 1000.0]))
        lows = [float(by_id[oid]["module"].get("fMinHz") or 20.0) for oid in reached]
        if lows:
            out[ch] = min(lows)
    return out


class VirtualBass:
    """Streaming virtual bass on the channel bed (audio thread). configure() whenever the graph changes."""

    def __init__(self, fs: int = 48000, level_db: float = -3.0) -> None:
        self.fs = fs
        self.level_db = float(level_db)
        self.enabled = False
        self.cutoffs: dict[str, float] = {}      # active channels -> fc
        self._key: tuple | None = None
        self._state: dict[str, dict[str, np.ndarray]] = {}

    def configure(self, graph: dict[str, Any]) -> None:
        cut = {ch: fc for ch, fc in channel_cutoffs(graph).items() if fc > COVERED_HZ}
        key = tuple(sorted((ch, round(fc, 1)) for ch, fc in cut.items()))
        if key == self._key:
            return
        self._key, self.cutoffs = key, cut
        self._filters = {}
        for ch, fc in cut.items():
            lp = butter(4, fc, btype="low", fs=self.fs, output="sos")
            env = butter(2, ENV_HZ, btype="low", fs=self.fs, output="sos")
            bp = np.concatenate([butter(4, fc, btype="high", fs=self.fs, output="sos"),
                                 butter(2, min(4 * fc, 0.45 * self.fs), btype="low", fs=self.fs, output="sos")])
            self._filters[ch] = tuple(np.ascontiguousarray(s, dtype=np.float64) for s in (lp, env, bp))
        self._state = {ch: {"lp": np.zeros((1, len(f[0]), 2)), "env": np.zeros((1, len(f[1]), 2)),
                            "bp": np.zeros((1, len(f[2]), 2))} for ch, f in self._filters.items()}

    def harmonics(self, ch: str, x: np.ndarray) -> np.ndarray:
        lp, env_sos, bp = self._filters[ch]
        st = self._state[ch]
        low = sosfilt_rows(lp, x[None, :], st["lp"])[0]
        env = sosfilt_rows(env_sos, np.abs(low)[None, :], st["env"])[0] * (math.pi / 2)   # mean |sine| = 2A/pi
        u = np.clip(low / np.maximum(env, 1e-9), -1.0, 1.0)
        u2 = u * u
        t2, t3, t4 = 2 * u2 - 1, u * (4 * u2 - 3), 8 * u2 * (u2 - 1) + 1
        h = env * (HARMONICS[0] * t2 + HARMONICS[1] * t3 + HARMONICS[2] * t4)
        return sosfilt_rows(bp, h[None, :], st["bp"])[0] * 10 ** (self.level_db / 20)

    def process(self, sig: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        if not self.enabled or not self.cutoffs:
            return sig
        out = dict(sig)
        for ch in self.cutoffs:
            if ch in sig:
                x = np.asarray(sig[ch], dtype=np.float64)
                out[ch] = x + self.harmonics(ch, x)
        return out
