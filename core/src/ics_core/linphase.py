"""Linear-phase crossovers: the crossover's magnitude without its phase rotation.

A Linkwitz-Riley crossover sums to a flat magnitude, but the sum is an allpass: around each
crossover frequency the phase turns by 360 degrees (LR4) and the group delay has a bump, so
the tweeter's and the midrange's parts of a sound do not leave at the same time
[Linkwitz1976]. Its low-pass and high-pass magnitudes add up to one exactly,

    |LP(f)| + |HP(f)| = 1/(1+(f/fc)^4) + (f/fc)^4/(1+(f/fc)^4) = 1,

so the same two magnitudes realized as linear-phase FIR filters with equal delay sum to a
pure delay: flat magnitude and flat group delay [Lipshitz1983].

The cost is latency and pre-ringing. A linear-phase filter is symmetric in time, so it delays
everything by half its length, and its ringing starts before the main impulse. Both grow as
the crossover frequency falls (the filter must be about 4-8 periods of fc long), so this is
offered only for crossovers at or above `min_hz` (1 kHz by default, about 2.7 ms of
latency), which is where the phase rotation is fastest in time and where a car's main-path
latency budget allows it. Lower crossovers stay minimum-phase IIR.

`linearize(graph)` returns a new graph:
- every crossover stage (lr*-hp, lr*-lp) at or above min_hz becomes part of one FIR stage per
  output, with the product of their magnitudes and zero phase, delayed by (N-1)/2;
- matching allpasses (lr*-ap) at or above min_hz are removed: there is no phase left to match;
- every other output gets the same delay (an FIR with one tap), so time alignment is kept.
"""

from __future__ import annotations

import copy
import re
from typing import Any

import numpy as np

from .dsp import biquad_from_dict, response

_XO = re.compile(r"lr\d+-(hp|lp|ap)$")


def _is_linear_target(stage: dict[str, Any], min_hz: float) -> bool:
    return bool(_XO.match(stage.get("type", ""))) and float(stage.get("fcHz") or 0) >= min_hz


def design_fir(stages: list[dict[str, Any]], fs: int, taps: int, beta: float = 8.0, n_fft: int = 16384) -> np.ndarray:
    """Linear-phase FIR with the product of the stages' magnitudes (frequency sampling, Kaiser window)."""
    f = np.fft.rfftfreq(n_fft, 1 / fs)
    mag = np.ones(len(f))
    for st in stages:
        mag *= np.abs(response([biquad_from_dict(b) for b in st["biquads"]], f, fs))
    h = np.fft.irfft(mag, n_fft)                       # zero phase, centred on sample 0
    h = np.roll(h, taps // 2)[:taps]                   # centre at (taps-1)/2
    return h * np.kaiser(taps, beta)


def linearize(graph: dict[str, Any], min_hz: float = 1000.0, taps: int = 255) -> dict[str, Any]:
    if taps % 2 == 0:
        raise ValueError("taps must be odd (a whole-sample delay)")
    g = copy.deepcopy(graph)
    fs = int(g["sampleRate"])
    delay = (taps - 1) // 2
    for o in g["outputs"]:
        lin = [st for st in o["filters"] if _is_linear_target(st, min_hz)]
        keep = [st for st in o["filters"] if not _is_linear_target(st, min_hz)]
        xo = [st for st in lin if not st["type"].endswith("-ap")]
        if xo:
            h = design_fir(xo, fs, taps)
            stage = {"type": "fir-linear-phase", "role": "crossover", "fcHz": None, "taps": taps,
                     "replaces": [{"type": st["type"], "fcHz": st["fcHz"]} for st in lin],
                     "biquads": [], "fir": [round(float(v), 12) for v in h]}
        else:
            stage = {"type": "delay", "role": "latency-match", "fcHz": None,
                     "replaces": [{"type": st["type"], "fcHz": st["fcHz"]} for st in lin],
                     "biquads": [], "fir": [0.0] * delay + [1.0]}
        o["filters"] = keep + [stage]
    g["linearPhase"] = {"minHz": min_hz, "taps": taps, "latencyMs": round(delay / fs * 1000, 3)}
    return g


def fir_response(stages: list[dict[str, Any]], freqs: np.ndarray, fs: float) -> np.ndarray:
    """Response of the FIR parts of a stage list (1 where there are none)."""
    h = np.ones(len(freqs), dtype=complex)
    for st in stages:
        taps = st.get("fir")
        if taps:
            n = np.arange(len(taps))
            h *= np.exp(-2j * np.pi * np.outer(freqs, n) / fs) @ np.asarray(taps, dtype=float)
    return h
