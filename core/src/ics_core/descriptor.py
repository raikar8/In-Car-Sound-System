"""Speaker module descriptors (spec/module-descriptor.schema.json)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .schemas import validate

KINDS = ("subwoofer", "woofer", "midrange", "tweeter", "fullrange", "coax2way")

# Conservative driver limits per kind, used when a descriptor does not declare its own (typical
# car-audio drivers in closed boxes or doors). A real module states measured values [Klippel].
# xmax: linear excursion (mm, peak); xfs: excursion for full scale below resonance (mm);
# ampx: amplifier full-scale power as a multiple of the rated power; taus: thermal time constants.
PROTECTION_DEFAULTS: dict[str, dict[str, float | None]] = {
    "subwoofer": {"xmaxMm": 10.0, "qtc": 0.71, "xfs": 1.6, "ampx": 1.5, "tauCoilS": 8.0, "tauMagnetS": 120.0},
    "woofer":    {"xmaxMm": 5.0, "qtc": 0.9, "xfs": 1.5, "ampx": 1.5, "tauCoilS": 5.0, "tauMagnetS": 90.0},
    "coax2way":  {"xmaxMm": 3.5, "qtc": 0.9, "xfs": 1.4, "ampx": 1.5, "tauCoilS": 4.0, "tauMagnetS": 60.0},
    "fullrange": {"xmaxMm": 2.0, "qtc": 1.0, "xfs": 1.3, "ampx": 1.5, "tauCoilS": 3.0, "tauMagnetS": 60.0},
    "midrange":  {"xmaxMm": 1.5, "qtc": 1.0, "xfs": 1.2, "ampx": 1.5, "tauCoilS": 3.0, "tauMagnetS": 60.0},
    "tweeter":   {"xmaxMm": None, "qtc": 1.0, "xfs": 1.0, "ampx": 1.5, "tauCoilS": 2.0, "tauMagnetS": 40.0},
}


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

    def protection(self) -> dict[str, float | None]:
        """Driver limits for dynamic protection: declared values, else defaults for the kind.

        Excursion is modelled as a closed-box driver: displacement follows a 2nd-order low-pass
        at fsHz (Q = qtc), flat at excursionMmAtFullScale below resonance. A tweeter has no
        excursion model (its high-pass keeps it far above resonance).
        """
        d = PROTECTION_DEFAULTS[self.kind]
        p = dict(self.raw.get("protection") or {})
        xmax = p.get("xmaxMm", d["xmaxMm"])
        return {
            "xmaxMm": xmax,
            "fsHz": float(p.get("fsHz", self.f_min_hz)),
            "qtc": float(p.get("qtc", d["qtc"])),
            "excursionMmAtFullScale": None if xmax is None else float(p.get("excursionMmAtFullScale", d["xfs"] * xmax)),
            "ratedPowerW": self.power_w,
            "ampPowerW": float(p.get("ampPowerW", d["ampx"] * self.power_w)),
            "tauCoilS": float(p.get("tauCoilS", d["tauCoilS"])),
            "tauMagnetS": float(p.get("tauMagnetS", d["tauMagnetS"])),
            "declared": sorted(p),
        }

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
