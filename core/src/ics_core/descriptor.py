"""Speaker module descriptors (spec/module-descriptor.schema.json)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .schemas import validate

KINDS = ("subwoofer", "woofer", "midrange", "tweeter", "fullrange", "coax2way")


@dataclass(frozen=True)
class ModuleDescriptor:
    id: str
    vendor: str
    model: str
    hw_rev: str
    kind: str
    f_min_hz: float
    f_max_hz: float
    hp_min_hz: float
    lp_max_hz: float | None
    sensitivity_db: float
    power_w: float
    latency_samples: int
    acoustic_offset_mm: float
    fw_version: str | None = None
    signature: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False, hash=False)

    @property
    def signed(self) -> bool:
        # Phase 0 only checks that a signature is present; cryptographic verification comes later.
        return bool(self.signature)

    @property
    def model_key(self) -> str:
        """Identity of the model (not the individual unit) used for the topology hash."""
        return f"{self.vendor}|{self.model}|{self.hw_rev}"

    @property
    def band_center_hz(self) -> float:
        return math.sqrt(self.f_min_hz * self.f_max_hz)

    @classmethod
    def from_dict(cls, doc: dict[str, Any]) -> ModuleDescriptor:
        validate(doc, "module-descriptor")
        band = doc["band"]
        if band["fMinHz"] >= band["fMaxHz"]:
            raise ValueError(f"{doc['model']}: band.fMinHz must be below band.fMaxHz")
        return cls(
            id=doc["id"],
            vendor=doc["vendor"],
            model=doc["model"],
            hw_rev=doc["hwRev"],
            kind=doc["kind"],
            f_min_hz=float(band["fMinHz"]),
            f_max_hz=float(band["fMaxHz"]),
            hp_min_hz=float(doc["hpMinHz"]),
            lp_max_hz=None if doc.get("lpMaxHz") is None else float(doc["lpMaxHz"]),
            sensitivity_db=float(doc["sensitivityDb"]),
            power_w=float(doc["powerW"]),
            latency_samples=int(doc["latencySamples"]),
            acoustic_offset_mm=float(doc["acousticOffsetMm"]),
            fw_version=doc.get("fwVersion"),
            signature=doc.get("signature"),
            raw=doc,
        )


def load_descriptor(path: str | Path) -> ModuleDescriptor:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return ModuleDescriptor.from_dict(doc)
