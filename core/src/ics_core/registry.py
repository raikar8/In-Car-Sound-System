"""Module Registry: which module sits in which slot, and in which mode."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .descriptor import ModuleDescriptor
from .issues import Issue
from .vehicle import VehicleProfile

# Generic (unsigned) mode: half an octave of extra high-pass margin and a 3 dB trim.
GENERIC_HP_FACTOR = math.sqrt(2.0)
GENERIC_TRIM_DB = -3.0


@dataclass(frozen=True)
class InstalledModule:
    slot: str
    descriptor: ModuleDescriptor
    generic_mode: bool = False

    @property
    def kind(self) -> str:
        return self.descriptor.kind

    @property
    def f_min_hz(self) -> float:
        return self.descriptor.f_min_hz

    @property
    def f_max_hz(self) -> float:
        return self.descriptor.f_max_hz

    @property
    def hp_min_hz(self) -> float:
        hp = self.descriptor.hp_min_hz
        return hp * GENERIC_HP_FACTOR if self.generic_mode else hp

    @property
    def lp_max_hz(self) -> float | None:
        return self.descriptor.lp_max_hz

    @property
    def trim_db(self) -> float:
        return GENERIC_TRIM_DB if self.generic_mode else 0.0


class ModuleRegistry:
    """Tracks attached modules. Mirrors what the Discovery Manager reports on the bus."""

    def __init__(self, vehicle: VehicleProfile) -> None:
        self.vehicle = vehicle
        self._modules: dict[str, InstalledModule] = {}

    def attach(self, slot_id: str, descriptor: ModuleDescriptor) -> list[Issue]:
        if slot_id not in self.vehicle.slots:
            raise KeyError(f"slot '{slot_id}' is not defined for vehicle '{self.vehicle.id}'")
        slot = self.vehicle.slots[slot_id]
        issues: list[Issue] = []

        if slot.allowed_kinds and descriptor.kind not in slot.allowed_kinds:
            issues.append(Issue("warning", "kind-not-allowed",
                                f"{descriptor.kind} is not listed for this slot {list(slot.allowed_kinds)}", slot_id))
        if slot.free:
            pass                                    # group is assigned once the module is located
        elif slot.group == "LFE" and descriptor.kind != "subwoofer":
            issues.append(Issue("warning", "non-sub-in-lfe",
                                f"{descriptor.kind} in a subwoofer slot", slot_id))
        if descriptor.kind == "subwoofer" and slot.group != "LFE":
            issues.append(Issue("warning", "sub-outside-lfe",
                                f"subwoofer installed in non-LFE group {slot.group}", slot_id))

        generic = not descriptor.signed
        if generic:
            issues.append(Issue("warning", "generic-mode",
                                "unsigned descriptor: conservative high-pass and -3 dB trim applied", slot_id))
        if slot_id in self._modules:
            issues.append(Issue("info", "replaced", f"replaced {self._modules[slot_id].descriptor.model}", slot_id))

        self._modules[slot_id] = InstalledModule(slot_id, descriptor, generic)
        return issues

    def detach(self, slot_id: str) -> InstalledModule:
        return self._modules.pop(slot_id)

    def installed(self) -> list[InstalledModule]:
        return [self._modules[k] for k in sorted(self._modules)]

    def __len__(self) -> int:
        return len(self._modules)
