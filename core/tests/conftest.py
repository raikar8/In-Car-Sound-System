from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from ics_core.descriptor import ModuleDescriptor
from ics_core.install import load_install
from ics_core.vehicle import load_vehicle

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "examples"


def make_descriptor(
    kind: str,
    f_min: float,
    f_max: float,
    hp_min: float,
    lp_max: float | None = None,
    *,
    model: str | None = None,
    signed: bool = True,
    sensitivity: float = 88.0,
    latency: int = 24,
    offset_mm: float = 0.0,
) -> ModuleDescriptor:
    model = model or f"T-{kind}-{int(f_min)}-{int(f_max)}"
    doc = {
        "schema": "ics.module/1",
        "id": str(uuid.uuid4()),
        "vendor": "Test",
        "model": model,
        "hwRev": "A",
        "kind": kind,
        "band": {"fMinHz": f_min, "fMaxHz": f_max},
        "hpMinHz": hp_min,
        "lpMaxHz": lp_max,
        "sensitivityDb": sensitivity,
        "powerW": 50,
        "latencySamples": latency,
        "acousticOffsetMm": offset_mm,
    }
    if signed:
        doc["signature"] = "ed25519:TEST"
    return ModuleDescriptor.from_dict(doc)


@pytest.fixture
def sedan():
    return load_vehicle(EXAMPLES / "vehicles" / "generic-sedan.yaml")


@pytest.fixture
def full_install():
    return load_install(EXAMPLES / "installs" / "sedan-full.yaml")


@pytest.fixture
def basic_install():
    return load_install(EXAMPLES / "installs" / "sedan-basic.yaml")
