"""Vehicle profiles (spec/vehicle-profile.schema.json): seats, slots and presets."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .schemas import validate

Vec3 = tuple[float, float, float]


def distance(a: Vec3, b: Vec3) -> float:
    return math.dist(a, b)


def centroid(points: list[Vec3]) -> Vec3:
    n = len(points)
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


@dataclass(frozen=True)
class Seat:
    name: str
    ear: Vec3
    row: str
    side: str


@dataclass(frozen=True)
class Slot:
    id: str
    pos: Vec3
    group: str
    allowed_kinds: tuple[str, ...] | None = None

    @property
    def side(self) -> str:
        """'left', 'right' or 'center', derived from the group name."""
        if self.group in ("C", "LFE"):
            return "center"
        return "left" if self.group.endswith("L") else "right"


@dataclass(frozen=True)
class VehicleProfile:
    id: str
    seats: dict[str, Seat]
    slots: dict[str, Slot]
    presets: dict[str, tuple[str, ...]]
    cabin: dict[str, Any] | None = None

    def preset_reference(self, preset: str) -> Vec3:
        """Point that delays and levels are optimized for: centroid of the preset's seats."""
        return centroid([self.seats[s].ear for s in self.presets[preset]])

    @classmethod
    def from_dict(cls, doc: dict[str, Any]) -> VehicleProfile:
        validate(doc, "vehicle-profile")
        seats = {
            name: Seat(name=name, ear=tuple(s["ear"]), row=s["row"], side=s["side"])
            for name, s in doc["seats"].items()
        }
        slots = {
            sid: Slot(
                id=sid,
                pos=tuple(s["pos"]),
                group=s["group"],
                allowed_kinds=tuple(s["allowedKinds"]) if "allowedKinds" in s else None,
            )
            for sid, s in doc["slots"].items()
        }
        presets = {name: tuple(seat_list) for name, seat_list in doc["presets"].items()}

        for name, seat_list in presets.items():
            unknown = [s for s in seat_list if s not in seats]
            if unknown:
                raise ValueError(f"preset '{name}' references unknown seats {unknown}")
        for slot in slots.values():
            if slot.group.startswith("HR_"):
                seat = slot.group.split("_")[1]
                if seat not in seats:
                    raise ValueError(f"slot {slot.id}: headrest group {slot.group} names unknown seat '{seat}'")
        cabin = doc.get("cabin")
        if cabin:
            lo, hi = cabin["boxMin"], cabin["boxMax"]
            if any(a >= b for a, b in zip(lo, hi)):
                raise ValueError("cabin.boxMin must be below cabin.boxMax on every axis")
            points = [(f"slot {s.id}", s.pos) for s in slots.values()] + [(f"seat {s.name}", s.ear) for s in seats.values()]
            outside = [name for name, p in points if any(not (a <= v <= b) for v, a, b in zip(p, lo, hi))]
            if outside:
                raise ValueError(f"outside the cabin box: {outside}")
            unknown = [s for s in cabin.get("occupants", []) if s not in seats]
            if unknown:
                raise ValueError(f"cabin.occupants references unknown seats {unknown}")
        return cls(id=doc["vehicle"], seats=seats, slots=slots, presets=presets, cabin=cabin)


def load_vehicle(path: str | Path) -> VehicleProfile:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return VehicleProfile.from_dict(doc)
