"""Cabin-layer tunes. Phase 0 implements the safe default tune only.

Safe default (no microphone): delays and levels from vehicle-profile geometry, per preset.
- Delay: every output's sound arrives at the preset's reference point at the same time,
  including module latency and acoustic-centre offset.
- Level: a point-source estimate (sensitivity - 20 log10 distance) is equalized by
  attenuating the louder outputs, so the safe default never boosts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .eqfit import Peq
from .topology import Topology
from .vehicle import VehicleProfile, distance

SPEED_OF_SOUND_M_S = 343.0
MIN_DISTANCE_M = 0.1


@dataclass(frozen=True)
class OutputTune:
    delay_samples: int
    gain_db: float


@dataclass(frozen=True)
class ToneControls:
    """User tilt on top of the target curve."""

    bass_db: float = 0.0
    bass_hz: float = 100.0
    treble_db: float = 0.0
    treble_hz: float = 8000.0


@dataclass
class Tune:
    source: str  # "safe-default" | "measured" | "library"
    topology_hash: str
    sample_rate: int
    presets: dict[str, dict[str, OutputTune]]
    tone: ToneControls = field(default_factory=ToneControls)
    eq: dict[str, tuple[Peq, ...]] = field(default_factory=dict)      # cabin EQ per output (all presets)
    polarity: dict[str, int] = field(default_factory=dict)            # -1 compensates a reversed module
    preset_eq: dict[str, dict[str, tuple[Peq, ...]]] = field(default_factory=dict)  # preset -> slot -> EQ (subwoofers)


def safe_default_tune(topology: Topology, vehicle: VehicleProfile, fs: int = 48000) -> Tune:
    presets: dict[str, dict[str, OutputTune]] = {}
    outputs = topology.outputs

    for preset in sorted(vehicle.presets):
        ref = vehicle.preset_reference(preset)
        arrival: dict[str, float] = {}
        level: dict[str, float] = {}
        for out in outputs:
            d = distance(vehicle.slots[out.slot].pos, ref) + out.module.descriptor.acoustic_offset_mm / 1000
            d = max(d, MIN_DISTANCE_M)
            arrival[out.slot] = d / SPEED_OF_SOUND_M_S + out.module.descriptor.latency_samples / fs
            level[out.slot] = out.module.descriptor.sensitivity_db - 20 * math.log10(d)

        latest = max(arrival.values())
        quietest = min(level.values())
        presets[preset] = {
            out.slot: OutputTune(
                delay_samples=round((latest - arrival[out.slot]) * fs),
                gain_db=round(quietest - level[out.slot] + out.module.trim_db, 2),
            )
            for out in outputs
        }

    return Tune(source="safe-default", topology_hash=topology.hash, sample_rate=fs, presets=presets)
