"""Manual tuning: an engineer's edits layered on top of an automatic tune.

The edits are kept as a *delta* per output slot (not a copy of the graph), so they survive
re-solving the topology: when a module is unplugged its edits are set aside, and when the same
slot comes back they apply again. Applying the delta to a base graph gives a new graph that goes
through exactly the same protection check and click-free swap as any other graph.

Per output, an engineer can (the usual hands-on tuning moves, see docs/references.md
[Toole2018], [AES-TCAA]):
- add parametric EQ on top of the automatic cabin EQ (peak / low shelf / high shelf),
- trim the level and the delay (delay steps are fine enough for phase alignment at crossovers),
- invert the polarity,
- move a crossover or band-limiting filter (not the protective high-pass).
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from .dsp import crossover_biquads
from .eqfit import Peq
from .graph import _bq

MAX_FILTERS = 10
LIMITS = {
    "fcHz": (20.0, 20000.0),
    "q": (0.3, 12.0),
    "gainDb": (-18.0, 9.0),
    "trimDb": (-24.0, 6.0),
    "delayMs": (-5.0, 10.0),
}
EDITABLE_ROLES = ("xo", "band", "bass")
_STAGE = re.compile(r"^lr(\d+)-(hp|lp|ap)$")


def _clip(name: str, value: float) -> float:
    lo, hi = LIMITS[name]
    return float(min(max(float(value), lo), hi))


@dataclass
class ManualFilter:
    kind: str          # peak | lowshelf | highshelf
    fc_hz: float
    q: float
    gain_db: float
    enabled: bool = True

    @staticmethod
    def from_dict(d: dict[str, Any]) -> ManualFilter:
        kind = d.get("kind", "peak")
        if kind not in ("peak", "lowshelf", "highshelf"):
            raise ValueError(f"filter kind must be peak, lowshelf or highshelf, not {kind!r}")
        return ManualFilter(kind, _clip("fcHz", d.get("fcHz", 1000)), _clip("q", d.get("q", 1.0)),
                            _clip("gainDb", d.get("gainDb", 0.0)), bool(d.get("enabled", True)))

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "fcHz": self.fc_hz, "q": self.q, "gainDb": self.gain_db, "enabled": self.enabled}


@dataclass
class OutputEdit:
    filters: list[ManualFilter] = field(default_factory=list)
    trim_db: float = 0.0
    delay_ms: float = 0.0
    invert: bool = False
    crossover_hz: dict[int, float] = field(default_factory=dict)    # stage index in output "filters" -> fc

    def is_empty(self) -> bool:
        return not (self.filters or self.trim_db or self.delay_ms or self.invert or self.crossover_hz)

    def as_dict(self) -> dict[str, Any]:
        return {"filters": [f.as_dict() for f in self.filters], "trimDb": self.trim_db, "delayMs": self.delay_ms,
                "invert": self.invert, "crossoverHz": {str(k): v for k, v in self.crossover_hz.items()}}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> OutputEdit:
        return OutputEdit([ManualFilter.from_dict(f) for f in d.get("filters", [])][:MAX_FILTERS],
                          _clip("trimDb", d.get("trimDb", 0.0)), _clip("delayMs", d.get("delayMs", 0.0)),
                          bool(d.get("invert", False)),
                          {int(k): _clip("fcHz", v) for k, v in d.get("crossoverHz", {}).items()})


@dataclass
class ManualTune:
    base: str = "calibrated"                     # which automatic tune the edits sit on
    outputs: dict[str, OutputEdit] = field(default_factory=dict)

    def edit(self, slot: str) -> OutputEdit:
        return self.outputs.setdefault(slot, OutputEdit())

    def apply_op(self, slot: str, op: str, args: dict[str, Any]) -> None:
        """One engineer action. Raises ValueError on a bad request (nothing is changed then)."""
        e = copy.deepcopy(self.edit(slot))
        if op == "addFilter":
            if len(e.filters) >= MAX_FILTERS:
                raise ValueError(f"at most {MAX_FILTERS} manual filters per speaker")
            e.filters.append(ManualFilter.from_dict(args))
        elif op == "setFilter":
            e.filters[int(args["index"])] = ManualFilter.from_dict(args)
        elif op == "removeFilter":
            e.filters.pop(int(args["index"]))
        elif op == "trim":
            e.trim_db = _clip("trimDb", args["db"])
        elif op == "delay":
            e.delay_ms = _clip("delayMs", args["ms"])
        elif op == "invert":
            e.invert = bool(args["invert"])
        elif op == "crossover":
            idx = int(args["stage"])
            if args.get("fcHz") is None:
                e.crossover_hz.pop(idx, None)
            else:
                e.crossover_hz[idx] = _clip("fcHz", args["fcHz"])
        elif op == "reset":
            e = OutputEdit()
        else:
            raise ValueError(f"unknown tuning operation {op!r}")
        if e.is_empty():
            self.outputs.pop(slot, None)
        else:
            self.outputs[slot] = e

    def apply(self, graph: dict[str, Any]) -> dict[str, Any]:
        """Return a new graph = base graph + these edits. Edits for slots not in the graph are ignored."""
        g = copy.deepcopy(graph)
        fs = g["sampleRate"]
        g["tuneSource"] = f"manual on {graph.get('tuneSource', self.base)}"
        for o in g["outputs"]:
            e = self.outputs.get(o["slot"])
            if e is None:
                continue
            for idx, fc in e.crossover_hz.items():
                if idx >= len(o["filters"]):
                    raise ValueError(f"{o['slot']} has no filter {idx}")
                st = o["filters"][idx]
                m = _STAGE.match(st["type"])
                if not m or st.get("role") not in EDITABLE_ROLES:
                    raise ValueError(f"{o['slot']}: filter {idx} ({st.get('role')}) cannot be moved")
                st["fcHz"] = round(fc, 2)
                st["biquads"] = [_bq(b) for b in crossover_biquads(m.group(2), fc, int(m.group(1)), fs)]
                st["edited"] = True
            o["eq"] = o["eq"] + [
                {"type": f.kind, "role": "manual-eq", "fcHz": round(f.fc_hz, 2), "q": round(f.q, 3),
                 "gainDb": round(f.gain_db, 2), "biquads": [_bq(Peq(f.fc_hz, f.q, f.gain_db, f.kind).biquad(fs))]}
                for f in e.filters if f.enabled and f.gain_db
            ]
            if e.invert:
                o["polarity"] = -o["polarity"]
            for p in o["presets"].values():
                p["gainDb"] = round(p["gainDb"] + e.trim_db, 2)
                p["delaySamples"] = int(p["delaySamples"] + round(e.delay_ms * fs / 1000))
        # Delays cannot be negative: shift every output by the same amount (keeps relative timing).
        for preset in g["presets"]:
            low = min((o["presets"][preset]["delaySamples"] for o in g["outputs"] if preset in o["presets"]), default=0)
            if low < 0:
                for o in g["outputs"]:
                    if preset in o["presets"]:
                        o["presets"][preset]["delaySamples"] -= low
        return g

    def as_dict(self) -> dict[str, Any]:
        return {"base": self.base, "outputs": {s: e.as_dict() for s, e in sorted(self.outputs.items())}}

    @staticmethod
    def from_dict(d: dict[str, Any]) -> ManualTune:
        return ManualTune(d.get("base", "calibrated"),
                          {s: OutputEdit.from_dict(e) for s, e in d.get("outputs", {}).items()})
