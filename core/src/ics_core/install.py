"""Virtual installations: a YAML file that stands in for what the Discovery Manager finds on the bus.

    vehicle: ../vehicles/generic-sedan.yaml
    modules:
      FL_DOOR_LOW: ../modules/woofer-165.json
      AUX_1: { module: ../modules/height-100.json, at: [0.0, -0.40, 1.24] }

A module in a free slot gives `at`: where it is physically mounted. Only the simulation uses
it (it is the "truth" the virtual microphones hear); the hub never reads it, it locates the
module acoustically instead, as it would in a real car.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .descriptor import load_descriptor
from .issues import Issue
from .registry import ModuleRegistry
from .vehicle import Vec3, VehicleProfile, load_vehicle


@dataclass
class Installation:
    vehicle: VehicleProfile
    registry: ModuleRegistry
    issues: list[Issue]
    physical: dict[str, Vec3] = field(default_factory=dict)   # simulation truth for free slots
    path: Path | None = None


def load_install(path: str | Path) -> Installation:
    path = Path(path)
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or "vehicle" not in doc or "modules" not in doc:
        raise ValueError(f"{path}: an installation needs 'vehicle' and 'modules'")

    base = path.parent
    vehicle = load_vehicle(base / doc["vehicle"])
    registry = ModuleRegistry(vehicle)
    issues: list[Issue] = []
    physical: dict[str, Vec3] = {}
    for slot, entry in sorted((doc["modules"] or {}).items()):
        if isinstance(entry, dict):
            desc_path = entry["module"]
            if "at" in entry:
                physical[slot] = tuple(float(v) for v in entry["at"])
        else:
            desc_path = entry
        if slot in vehicle.slots and vehicle.slots[slot].free and slot not in physical:
            raise ValueError(f"{path}: module in free slot {slot} needs 'at' (its mounting position) for simulation")
        issues.extend(registry.attach(slot, load_descriptor(base / desc_path)))
    return Installation(vehicle, registry, issues, physical, path)
