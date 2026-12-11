"""Virtual installations: a YAML file that stands in for what the Discovery Manager finds on the bus.

    vehicle: ../vehicles/generic-sedan.yaml
    modules:
      FL_DOOR_LOW: ../modules/woofer-165.json
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .descriptor import load_descriptor
from .issues import Issue
from .registry import ModuleRegistry
from .vehicle import VehicleProfile, load_vehicle


@dataclass
class Installation:
    vehicle: VehicleProfile
    registry: ModuleRegistry
    issues: list[Issue]


def load_install(path: str | Path) -> Installation:
    path = Path(path)
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or "vehicle" not in doc or "modules" not in doc:
        raise ValueError(f"{path}: an installation needs 'vehicle' and 'modules'")

    base = path.parent
    vehicle = load_vehicle(base / doc["vehicle"])
    registry = ModuleRegistry(vehicle)
    issues: list[Issue] = []
    for slot, desc_path in sorted((doc["modules"] or {}).items()):
        issues.extend(registry.attach(slot, load_descriptor(base / desc_path)))
    return Installation(vehicle, registry, issues)
