# In-Car Sound System

A modular, plug-and-play in-car sound system. Speaker modules (dashboard center, tweeters, midranges, woofers, subwoofer, height/overhead, headrest) can be connected, identified, and auto-configured by a central DSP: crossovers, delays, levels and EQ are derived from whichever modules are present.

## Repository layout

| Path | Contents |
|---|---|
| `docs/architecture/system-architecture.md` | System architecture: modules, discovery, topology engine, calibration, signal chain, build plan |
| `docs/speaker-frequency-ranges.md` | Which speaker type covers which frequency band in a car cabin, and why |
| `docs/research/car-audio-tuning-and-speaker-eq.md` | Research report: loudspeaker equalization ("flattening") and how OEMs and premium brands tune car audio |
| `docs/research/notes/` | Source notes behind the report, with citations |
| `spec/` | JSON Schemas: module descriptor, vehicle profile |
| `core/` | Control plane in Python (Phase 0): registry, topology engine, safe default tune, DSP graph builder. See [core/README.md](core/README.md) |
| `examples/` | Virtual modules, a generic sedan profile, and virtual installations |

## Status

**Phase 0 (simulation)** in progress: the topology engine, safe default tune and DSP graph builder run against virtual installations. Next: cabin impulse-response simulation and the calibration solver.

## Quick start

```powershell
cd core
uv sync
uv run ics-core solve ../examples/installs/sedan-full.yaml
uv run pytest
```
