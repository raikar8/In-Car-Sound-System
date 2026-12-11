"""DSP Graph Builder: compiles topology + tune into the config the audio plane executes.

Graph model (schema "ics.graph/1"):
- Buses: "v:<channel>" virtual inputs, "g:<group>" group buses, "o:<slot>" outputs.
- master: filters applied to every virtual input (tone controls).
- edges: gain + filters from a bus to a bus, evaluated in this order:
    1. v:* -> g:*   routing / fold-down
    2. g:* -> g:*   bass redirects, in busOrder (sources before targets)
- outputs: g:* -> o:* with band filters, cabin EQ, polarity, plus per-preset delay and gain.
The result is plain JSON and deterministic for identical inputs.
"""

from __future__ import annotations

import json
from typing import Any

from .dsp import Biquad, crossover_biquads, high_shelf, low_shelf
from .topology import FilterSpec, Topology
from .tune import Tune

GRAPH_SCHEMA = "ics.graph/1"
_ROUND = 12


def _bq(bq: Biquad) -> dict[str, float]:
    return {k: round(v, _ROUND) for k, v in bq.as_dict().items()}


def _filter_stage(spec: FilterSpec, fs: int) -> dict[str, Any]:
    return {
        "type": f"lr{spec.order}-{spec.type}",
        "role": spec.role,
        "fcHz": spec.fc_hz,
        "biquads": [_bq(b) for b in crossover_biquads(spec.type, spec.fc_hz, spec.order, fs)],
    }


def _eq_stages(filters, fs: int) -> list[dict[str, Any]]:
    return [
        {"type": p.kind, "role": "cabin-eq", "fcHz": round(p.fc_hz, 2), "q": round(p.q, 3),
         "gainDb": round(p.gain_db, 2), "biquads": [_bq(p.biquad(fs))]}
        for p in filters
    ]


def _tone_stages(tune: Tune) -> list[dict[str, Any]]:
    t, fs = tune.tone, tune.sample_rate
    stages = []
    if t.bass_db:
        stages.append({"type": "low-shelf", "role": "tone", "fcHz": t.bass_hz, "gainDb": t.bass_db,
                       "biquads": [_bq(low_shelf(t.bass_hz, t.bass_db, fs))]})
    if t.treble_db:
        stages.append({"type": "high-shelf", "role": "tone", "fcHz": t.treble_hz, "gainDb": t.treble_db,
                       "biquads": [_bq(high_shelf(t.treble_hz, t.treble_db, fs))]})
    return stages


def build_graph(topology: Topology, tune: Tune) -> dict[str, Any]:
    if tune.topology_hash != topology.hash:
        raise ValueError(f"tune is for topology {tune.topology_hash}, not {topology.hash}")
    fs = tune.sample_rate

    edges: list[dict[str, Any]] = []
    for ch in topology.virtual_channels:
        for group, gain in topology.routing.get(ch, ()):
            filters = topology.input_filters.get(ch, ()) if group == ch else ()
            edges.append({"src": f"v:{ch}", "dst": f"g:{group}", "gainDb": gain,
                          "filters": [_filter_stage(f, fs) for f in filters]})

    order = topology.group_order()
    for name in order:
        redirect = topology.groups[name].redirect
        if not redirect:
            continue
        stages = [_filter_stage(f, fs) for f in redirect.filters]
        for target, gain in redirect.targets:
            edges.append({"src": f"g:{name}", "dst": f"g:{target}", "gainDb": gain, "filters": stages})

    outputs = []
    for out in topology.outputs:
        d = out.module.descriptor
        outputs.append({
            "id": f"o:{out.slot}",
            "slot": out.slot,
            "src": f"g:{out.group}",
            "module": {"vendor": d.vendor, "model": d.model, "hwRev": d.hw_rev, "kind": d.kind,
                       "genericMode": out.module.generic_mode,
                       # Protection limits: the audio plane refuses a graph that would drive a
                       # module below its safe high-pass frequency.
                       "hpMinHz": d.hp_min_hz, "fMinHz": d.f_min_hz, "fMaxHz": d.f_max_hz,
                       # Dynamic protection (excursion, thermal) in the audio plane.
                       "powerW": d.power_w, "protection": d.protection()},
            "filters": [_filter_stage(f, fs) for f in out.filters],
            "eq": _eq_stages(tune.eq.get(out.slot, ()), fs),
            "polarity": tune.polarity.get(out.slot, 1),
            "presets": {
                preset: {
                    "delaySamples": per_out[out.slot].delay_samples,
                    "gainDb": per_out[out.slot].gain_db,
                    "eq": _eq_stages(tune.preset_eq.get(preset, {}).get(out.slot, ()), fs),
                }
                for preset, per_out in sorted(tune.presets.items())
            },
        })

    return {
        "schema": GRAPH_SCHEMA,
        "sampleRate": fs,
        "vehicle": topology.vehicle_id,
        "topologyHash": topology.hash,
        "tuneSource": tune.source,
        "presets": sorted(tune.presets),
        "virtualChannels": topology.virtual_channels,
        "master": {"filters": _tone_stages(tune)},
        "busOrder": [f"g:{g}" for g in order],
        "edges": edges,
        "outputs": outputs,
    }


def dumps(graph: dict[str, Any]) -> str:
    return json.dumps(graph, indent=2, sort_keys=True)
