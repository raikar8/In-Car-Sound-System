"""Simulation helpers: evaluate a compiled DSP graph in the frequency domain.

Modules are treated as ideal (flat, band-unlimited) so the result shows what the hub's
graph does on its own: routing, fold-down, crossovers, bass redirects, delays and gains.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .dsp import biquad_from_dict, response


def _stages_response(stages: list[dict[str, Any]], freqs: np.ndarray, fs: float) -> np.ndarray:
    h = np.ones(len(freqs), dtype=complex)
    for stage in stages:
        h *= response([biquad_from_dict(b) for b in stage["biquads"]], freqs, fs)
        if stage.get("fir"):                       # linear-phase crossover or latency match (linphase.py)
            n = np.arange(len(stage["fir"]))
            h *= np.exp(-2j * np.pi * np.outer(np.asarray(freqs, dtype=float), n) / fs) @ np.asarray(stage["fir"], dtype=float)
    return h


def _db_to_lin(db: float) -> float:
    return 10 ** (db / 20)


def channel_to_outputs(
    graph: dict[str, Any], channel: str, freqs: np.ndarray, preset: str | None = None
) -> dict[str, np.ndarray]:
    """Complex transfer function from one virtual channel to every output.

    With preset=None, per-output delays and gains are ignored (electrical view of the
    filter network). With a preset, its delays and gains are applied.
    """
    fs = graph["sampleRate"]
    freqs = np.asarray(freqs, dtype=float)
    bus: dict[str, np.ndarray] = {}
    master = _stages_response(graph["master"]["filters"], freqs, fs)

    for edge in graph["edges"]:
        if edge["src"] == f"v:{channel}":
            h = master * _db_to_lin(edge["gainDb"]) * _stages_response(edge["filters"], freqs, fs)
            bus[edge["dst"]] = bus.get(edge["dst"], 0) + h

    for src in graph["busOrder"]:
        if src not in bus:
            continue
        for edge in graph["edges"]:
            if edge["src"] == src:
                h = bus[src] * _db_to_lin(edge["gainDb"]) * _stages_response(edge["filters"], freqs, fs)
                bus[edge["dst"]] = bus.get(edge["dst"], 0) + h

    result: dict[str, np.ndarray] = {}
    for out in graph["outputs"]:
        if out["src"] not in bus:
            continue
        h = bus[out["src"]] * _stages_response(out["filters"] + out.get("eq", []), freqs, fs) * out["polarity"]
        if preset is not None:
            p = out["presets"][preset]
            h = h * _db_to_lin(p["gainDb"]) * np.exp(-2j * np.pi * freqs * p["delaySamples"] / fs)
            if p.get("eq"):
                h = h * _stages_response(p["eq"], freqs, fs)
        result[out["id"]] = h
    return result


def predict_at_mics(
    graph: dict[str, Any],
    acoustic: dict[str, np.ndarray],
    freqs: np.ndarray,
    channels: list[str],
    preset: str,
    mics: np.ndarray | None = None,
) -> np.ndarray:
    """Pressure at microphones when the given channels play the same signal.

    acoustic: slot -> (n_mics, n_freqs) measured (or simulated) transfer functions.
    Returns (n_selected_mics, n_freqs) complex.
    """
    total = None
    for ch in channels:
        for oid, e in channel_to_outputs(graph, ch, freqs, preset).items():
            a = acoustic[oid[2:]]
            a = a if mics is None else a[mics]
            total = a * e if total is None else total + a * e
    return total


def summed_response(graph: dict[str, Any], channel: str, freqs: np.ndarray, preset: str | None = None) -> np.ndarray:
    """Sum over all outputs (ideal coincident drivers)."""
    outs = channel_to_outputs(graph, channel, freqs, preset)
    total = np.zeros(len(freqs), dtype=complex)
    for h in outs.values():
        total += h
    return total
