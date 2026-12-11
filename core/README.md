# ics-core: control plane (Phase 0)

Python implementation of the hub's control plane from [`docs/architecture/system-architecture.md`](../docs/architecture/system-architecture.md). No hardware needed: virtual installations stand in for modules discovered on the bus.

```
descriptors + vehicle profile ─► ModuleRegistry ─► solve_topology() ─► safe_default_tune() ─► build_graph() ─► DSP graph JSON
```

| Module | Role |
|---|---|
| `descriptor.py`, `vehicle.py`, `schemas.py` | Load and validate module descriptors and vehicle profiles against [`spec/`](../spec) |
| `registry.py` | Which module is in which slot; generic (unsigned) mode |
| `crossover.py` | Tiers and crossover planning (LR4, LR8 for narrow overlaps, gap detection) |
| `channels.py` | Virtual channel bed and fold-down rules |
| `topology.py` | Topology Engine: groups, crossovers, bass management, phase matching, routing, topology hash |
| `tune.py` | Safe default tune: per-preset delays and levels from cabin geometry |
| `graph.py` | DSP Graph Builder: compiles everything into biquads, routing edges, delays and gains |
| `dsp.py` | Biquad design (RBJ), Linkwitz-Riley, matching allpasses, frequency response |
| `sim.py` | Evaluates a compiled graph in the frequency domain (ideal drivers) |
| `cli.py` | `ics-core solve` |

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```powershell
cd core
uv sync
```

## Run

```powershell
uv run ics-core solve ../examples/installs/sedan-full.yaml
```

```powershell
uv run ics-core solve ../examples/installs/sedan-full.yaml --remove CENTER_DASH --remove SUB_TRUNK --graph ../out/graph.json
```

The report lists groups, crossovers, bass redirects, per-output filters, channel routing and fold-downs, the safe default tune per preset, and a coherence check: each channel's outputs summed with ideal drivers should stay close to 0 dB.

## Test

```powershell
uv run pytest
```

## Key behaviours

- **Crossover planning:** adjacent tiers in a group cross at the geometric centre of `[upper low edge × √2, lower high edge ÷ √2]` with LR4; a narrow overlap uses LR8; no overlap is flagged as a band gap. A crossover is never placed below the upper module's `hpMinHz`.
- **Bass management:** with a subwoofer, every group is high-passed at `max(80 Hz, its own low edge)`. Bass up to 150 Hz goes to the sub; higher (small speakers such as headrests) goes to the same-side front door. Without a sub, groups are only protection high-passed, and small speakers still hand bass to the front doors.
- **Phase matching:** every path into a sum carries the same allpass chain (LR LP + HP = allpass), so multi-way groups and bass redirects sum flat.
- **Fold-down:** missing channels play on neighbours (e.g. no center → FL/FR at −3 dB). Headrest channels are only rendered when headrests are present.
- **Topology hash:** depends on slots and module models, not unit serial numbers, so swapping a failed module for the same model keeps its tune.
