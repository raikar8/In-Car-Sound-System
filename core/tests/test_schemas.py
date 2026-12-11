import copy
import json

import pytest

from ics_core.descriptor import ModuleDescriptor, load_descriptor
from ics_core.schemas import SchemaError
from ics_core.vehicle import VehicleProfile

from conftest import EXAMPLES


def _example_doc():
    return json.loads((EXAMPLES / "modules" / "tweeter-25.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", sorted((EXAMPLES / "modules").glob("*.json")), ids=lambda p: p.stem)
def test_example_modules_are_valid(path):
    d = load_descriptor(path)
    assert d.signed
    assert d.f_min_hz < d.f_max_hz


@pytest.mark.parametrize(
    "mutate, fragment",
    [
        (lambda d: d.pop("hpMinHz"), "hpMinHz"),
        (lambda d: d.update(kind="horn"), "kind"),
        (lambda d: d.update(id="not-a-uuid"), "id"),
        (lambda d: d.update(extra=1), "extra"),
        (lambda d: d.update(signature="rsa:abc"), "signature"),
    ],
)
def test_invalid_descriptor_rejected(mutate, fragment):
    doc = _example_doc()
    mutate(doc)
    with pytest.raises(SchemaError, match=fragment):
        ModuleDescriptor.from_dict(doc)


def test_inverted_band_rejected():
    doc = _example_doc()
    doc["band"] = {"fMinHz": 5000, "fMaxHz": 2000}
    with pytest.raises(ValueError, match="fMinHz"):
        ModuleDescriptor.from_dict(doc)


def _vehicle_doc():
    return {
        "schema": "ics.vehicle/1",
        "vehicle": "v",
        "seats": {"driver": {"ear": [0, 0, 1], "row": "front", "side": "left"}},
        "slots": {"FL_A": {"pos": [1, -0.5, 1], "group": "FL"}},
        "presets": {"driver": ["driver"]},
    }


def test_vehicle_preset_must_name_known_seats():
    doc = _vehicle_doc()
    doc["presets"]["all"] = ["driver", "ghost"]
    with pytest.raises(ValueError, match="ghost"):
        VehicleProfile.from_dict(doc)


def test_vehicle_headrest_group_must_name_known_seat():
    doc = _vehicle_doc()
    doc["slots"]["HR_X"] = {"pos": [0, 0, 1], "group": "HR_ghost_L"}
    with pytest.raises(ValueError, match="ghost"):
        VehicleProfile.from_dict(doc)


def test_vehicle_unknown_group_rejected():
    doc = copy.deepcopy(_vehicle_doc())
    doc["slots"]["FL_A"]["group"] = "MIDDLE"
    with pytest.raises(SchemaError, match="group"):
        VehicleProfile.from_dict(doc)
