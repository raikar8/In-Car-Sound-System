# In-Car Sound System

A modular, plug-and-play in-car sound system. Speaker modules (dashboard center, tweeters, midranges, woofers, subwoofer, height/overhead, headrest) can be connected, identified, and auto-configured by a central DSP: crossovers, delays, levels and EQ are derived from whichever modules are present.

## Repository layout

| Path | Contents |
|---|---|
| `docs/architecture/system-architecture.md` | System architecture: modules, discovery, topology engine, calibration, signal chain, build plan |
| `docs/speaker-frequency-ranges.md` | Which speaker type covers which frequency band in a car cabin, and why |
| `docs/research/car-audio-tuning-and-speaker-eq.md` | Research report: loudspeaker equalization ("flattening") and how OEMs and premium brands tune car audio |
| `docs/research/notes/` | Source notes behind the report, with citations |
| `docs/references.md` | Bibliography: every paper, book, standard, tool and datasheet the design and code draw on |
| `spec/` | JSON Schemas: module descriptor, vehicle profile |
| `core/` | Control plane in Python (Phase 0): registry, topology engine, DSP graph builder, cabin acoustic simulation, calibration solver. See [core/README.md](core/README.md) |
| `examples/` | Virtual modules, a generic sedan profile, and virtual installations |

## Status

**Phase 0 (simulation)** is complete.
- Virtual installations are solved into a DSP graph: crossovers, bass management, routing and a safe default tune.
- A simulated car cabin, with interior materials, seats and occupants, is "measured" with microphones at every seat.
- The calibration solver turns those measurements into a measured tune.

On the example sedan, the calibrated tune halves the deviation from the target curve at the driver's seat (5.1 → 2.3 dB RMS).

**Next:** Phase 1, a bench prototype with a real-time engine.

## Quick start

```powershell
cd core
uv sync
uv run ics-core solve ../examples/installs/sedan-full.yaml
uv run ics-core calibrate ../examples/installs/sedan-full.yaml --plot ../out/calibration.png
uv run pytest
```
