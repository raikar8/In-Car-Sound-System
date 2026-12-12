"""Block processor: executes a compiled DSP graph ("ics.graph/1") on audio.

This is the audio plane's reference implementation. It depends only on the graph JSON
(never on the topology engine), so the same graph can later be compiled for an automotive
DSP and checked sample by sample against this code.

Per block, in graph order:
  master tone filters on every virtual input
  v:* -> g:* edges (routing, fold-down, LFE band limit)
  g:* -> g:* edges in busOrder (bass redirects; edges that share filters are filtered once)
  g:* -> o:* band filters, cabin EQ, preset EQ, polarity, gain, delay

All filters are biquad cascades (scipy's sosfilt kernel, see fastfilt.py), one call per signal
path, with state carried between blocks.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .fastfilt import new_state, sosfilt_rows

GRAPH_SCHEMA = "ics.graph/1"


class GraphError(ValueError):
    """The graph cannot be executed safely."""


def _sos(stages: list[dict[str, Any]]) -> np.ndarray:
    rows = [[b["b0"], b["b1"], b["b2"], 1.0, b["a1"], b["a2"]] for st in stages for b in st["biquads"]]
    return np.asarray(rows, dtype=np.float64).reshape(-1, 6)


@dataclass
class _Chain:
    """A biquad cascade with its own state."""

    sos: np.ndarray
    zi: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        self.sos = np.ascontiguousarray(self.sos, dtype=np.float64)
        self.zi = new_state(1, len(self.sos))

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if not len(self.sos):
            return x
        return sosfilt_rows(self.sos, x[None], self.zi)[0]


class _Fir:
    """FIR stage: FFT convolution, overlap-add with the previous block's tail; a one-tap FIR
    (a pure delay, used to keep outputs time-aligned) is run as an exact delay line."""

    def __init__(self, taps: list[float]) -> None:
        self.h = np.asarray(taps, dtype=np.float64)
        nz = np.flatnonzero(self.h)
        self.pure = int(nz[0]) if len(nz) == 1 and self.h[nz[0]] == 1.0 else None
        self.hist = np.zeros(self.pure or 0)
        self.tail = np.zeros(len(self.h) - 1)

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.pure is not None:
            if self.pure == 0:
                return x
            buf = np.concatenate([self.hist, x])
            self.hist = buf[-self.pure:]
            return buf[: len(x)]
        n = len(x) + len(self.h) - 1
        m = 1 << (n - 1).bit_length()
        y = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(self.h, m), m)[:n]
        y[: len(self.tail)] += self.tail
        out, rest = y[: len(x)].copy(), y[len(x):]
        if len(rest) >= len(self.tail):
            self.tail = rest[: len(self.tail)].copy()
        else:
            self.tail = np.concatenate([rest, np.zeros(len(self.tail) - len(rest))])
        return out


class _Delay:
    def __init__(self, samples: int) -> None:
        self.n = int(samples)
        self.hist = np.zeros(self.n)

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.n == 0:
            return x
        buf = np.concatenate([self.hist, x])
        self.hist = buf[-self.n:]
        return buf[: len(x)]


def _lin(db: float) -> float:
    return 10 ** (db / 20)


class _EdgeChain:
    """An edge's filters: its biquads, then any FIR stages (sound-zone graphs put FIRs on edges)."""

    def __init__(self, stages: list[dict[str, Any]]) -> None:
        self.chain = _Chain(_sos(stages))
        self.firs = [_Fir(st["fir"]) for st in stages if st.get("fir")]

    def __call__(self, x: np.ndarray) -> np.ndarray:
        y = self.chain(x)
        for fir in self.firs:
            y = fir(y)
        return y


class GraphProcessor:
    """Runs one graph in one preset. Create a new instance to change graph or preset."""

    def __init__(self, graph: dict[str, Any], preset: str | None = None) -> None:
        if graph.get("schema") != GRAPH_SCHEMA:
            raise GraphError(f"unsupported graph schema {graph.get('schema')!r}")
        self.graph = graph
        self.fs = int(graph["sampleRate"])
        self.preset = preset or graph["presets"][-1]
        if self.preset not in graph["presets"]:
            raise GraphError(f"unknown preset {self.preset!r}; graph has {graph['presets']}")
        self.channels: list[str] = list(graph["virtualChannels"])
        self.output_ids: list[str] = [o["id"] for o in graph["outputs"]]

        master = _sos(graph["master"]["filters"])
        self._master_sos = np.ascontiguousarray(master, dtype=np.float64)
        self._master_zi = new_state(len(self.channels), len(master))

        self._in_edges = []
        for e in graph["edges"]:
            if e["src"].startswith("v:"):
                self._in_edges.append((self.channels.index(e["src"][2:]), e["dst"], _lin(e["gainDb"]), _EdgeChain(e["filters"])))

        # Redirects: one filter chain per (source, filter set), shared by all its targets.
        shared: dict[tuple[str, str], tuple[_Chain, list[tuple[str, float]]]] = {}
        for e in graph["edges"]:
            if e["src"].startswith("g:"):
                key = (e["src"], json.dumps(e["filters"], sort_keys=True))
                if key not in shared:
                    shared[key] = (_EdgeChain(e["filters"]), [])
                shared[key][1].append((e["dst"], _lin(e["gainDb"])))
        self._redirects: dict[str, list[tuple[_Chain, list[tuple[str, float]]]]] = {}
        for (src, _), entry in shared.items():
            self._redirects.setdefault(src, []).append(entry)
        self._bus_order: list[str] = list(graph["busOrder"])

        self._outputs = []
        for o in graph["outputs"]:
            p = o["presets"][self.preset]
            stages = o["filters"] + o.get("eq", []) + p.get("eq", [])
            gain = _lin(p["gainDb"]) * o["polarity"]
            firs = [_Fir(st["fir"]) for st in stages if st.get("fir")]
            self._outputs.append((o["src"], gain, _Chain(_sos(stages)), _Delay(p["delaySamples"]), firs))

    @property
    def n_outputs(self) -> int:
        return len(self._outputs)

    def process(self, x: np.ndarray) -> np.ndarray:
        """x: (n_virtual_channels, n) in virtualChannels order. Returns (n_outputs, n)."""
        x = np.asarray(x, dtype=np.float64)
        if x.shape[0] != len(self.channels):
            raise ValueError(f"expected {len(self.channels)} input channels, got {x.shape[0]}")
        n = x.shape[1]
        if len(self._master_sos):
            x = sosfilt_rows(self._master_sos, x, self._master_zi)

        bus: dict[str, np.ndarray] = {}
        for ch, dst, gain, chain in self._in_edges:
            y = chain(x[ch]) * gain
            bus[dst] = bus[dst] + y if dst in bus else y

        for src in self._bus_order:
            for chain, targets in self._redirects.get(src, ()):
                if src not in bus:
                    chain(np.zeros(n))         # keep state consistent
                    continue
                y = chain(bus[src])
                for dst, gain in targets:
                    bus[dst] = bus[dst] + gain * y if dst in bus else gain * y

        out = np.zeros((len(self._outputs), n))
        for i, (src, gain, chain, delay, firs) in enumerate(self._outputs):
            if src in bus:
                y = chain(bus[src]) * gain
                for fir in firs:
                    y = fir(y)
                out[i] = delay(y)
            else:
                z = np.zeros(n)
                for fir in firs:
                    z = fir(z)
                delay(z)
        return out


def check_protection(graph: dict[str, Any], margin_db: float = 12.0) -> list[str]:
    """Problems that make a graph unsafe for the connected modules.

    Rule (filter shape, independent of volume and level trims): below half its module's
    hpMinHz, every output must be at least margin_db below its own passband level, from every
    virtual channel. A level trim does not protect a driver: at high volume a tweeter trimmed
    down 15 dB but running full-range still receives full-scale bass. (An absolute check that
    included the preset gain let exactly that through; see tests.)
    """
    from ..sim import channel_to_outputs  # graph-only helper: no dependency on the topology engine

    fs = graph["sampleRate"]
    problems = []
    for o in graph["outputs"]:
        hp = o["module"].get("hpMinHz")
        if not hp:
            continue
        f_hi = min(float(o["module"].get("fMaxHz") or 20000.0), 0.45 * fs)
        below = np.geomspace(5.0, hp / 2, 24)
        band = np.geomspace(hp, max(f_hi, hp * 1.01), 48)
        resp = {ch: channel_to_outputs(graph, ch, np.concatenate([below, band])).get(o["id"])
                for ch in graph["virtualChannels"]}
        resp = {ch: np.abs(h) for ch, h in resp.items() if h is not None}
        if not resp:
            continue
        # Reference: the loudest the output ever plays in its own passband, from any channel.
        ref = max(float(np.max(h[len(below):])) for h in resp.values())
        for ch, h in resp.items():
            level = 20 * np.log10((float(np.max(h[:len(below)])) + 1e-12) / max(ref, 1e-9))
            if level > -margin_db:
                problems.append(f"{o['id']} ({o['module']['kind']}): only {-level:.1f} dB down below "
                                f"{hp / 2:.0f} Hz from {ch} (module needs a high-pass; hpMin {hp:.0f} Hz); "
                                f"needs >= {margin_db:.0f} dB")
                break
    return problems


def protection_warnings(graph: dict[str, Any]) -> list[dict[str, str]]:
    """Safe but questionable: an output whose high-pass corner sits below its module's rated
    minimum (hpMinHz). Allowed by check_protection, but it costs power handling and raises
    distortion, so a tuner should know."""
    from ..sim import channel_to_outputs

    fs = graph["sampleRate"]
    out = []
    for o in graph["outputs"]:
        hp = o["module"].get("hpMinHz")
        if not hp:
            continue
        f = np.array([0.8 * hp] + list(np.geomspace(hp, min(float(o["module"].get("fMaxHz") or 2e4), 0.45 * fs), 24)))
        level = []
        for ch in graph["virtualChannels"]:
            h = channel_to_outputs(graph, ch, f).get(o["id"])
            if h is not None:
                level.append(np.abs(h))
        if not level:
            continue
        mag = np.max(np.array(level), axis=0)
        rel = 20 * np.log10(mag[0] / max(float(np.max(mag[1:])), 1e-9) + 1e-12)
        if rel > -6:
            out.append({"level": "warning", "code": "below-rated-hp", "where": o["slot"],
                        "message": f"high-pass corner below the module's rated {hp:.0f} Hz "
                                   f"(only {-rel:.1f} dB down at {0.8 * hp:.0f} Hz): less power handling, more distortion"})
    return out
