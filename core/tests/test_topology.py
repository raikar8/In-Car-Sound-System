import pytest

from ics_core.registry import ModuleRegistry
from ics_core.topology import solve_topology

from conftest import make_descriptor


def codes(topo, level=None):
    return {i.code for i in topo.issues if level is None or i.level == level}


def test_full_sedan_front_is_three_way_with_bass_to_sub(full_install):
    topo = solve_topology(full_install.registry, full_install.vehicle)
    fl = topo.groups["FL"]
    assert [t.kind for t in fl.tiers] == ["woofer", "midrange", "tweeter"]
    assert [xo.status for xo in fl.crossovers] == ["ok", "ok"]
    assert fl.crossovers[0].fc_hz < fl.crossovers[1].fc_hz
    assert fl.redirect.fc_hz == 80.0
    assert fl.redirect.targets == (("LFE", 0.0),)


def test_full_sedan_small_speakers_redirect_by_size(full_install):
    topo = solve_topology(full_install.registry, full_install.vehicle)
    assert topo.groups["C"].redirect.fc_hz == 130.0          # fullrange center: its own low edge
    assert topo.groups["C"].redirect.targets == (("LFE", 0.0),)
    hr = topo.groups["HR_driver_L"].redirect
    assert hr.fc_hz == 220.0 and hr.targets == (("FL", 0.0),)  # too high for the sub: goes to the door
    assert topo.input_filters["LFE"][0].fc_hz == 120.0


def test_full_sedan_has_no_warnings(full_install):
    topo = solve_topology(full_install.registry, full_install.vehicle)
    assert full_install.issues == []
    assert codes(topo, "warning") == set() and codes(topo, "error") == set()
    assert topo.dropped == []
    assert all(topo.routing[ch] == ((ch, 0.0),) for ch in topo.virtual_channels)


def test_basic_sedan_folds_center_and_lfe_and_keeps_protection(basic_install):
    topo = solve_topology(basic_install.registry, basic_install.vehicle)
    assert topo.routing["C"] == (("FL", -3.0), ("FR", -3.0))
    assert topo.routing["LFE"] == (("FL", -3.0), ("FR", -3.0))
    assert topo.routing["TFL"] == (("SL", -3.0),)
    assert topo.routing["BL"] == (("SL", 0.0),)
    assert "HR_driver_L" not in topo.virtual_channels  # headrests are only rendered when present
    fl = topo.groups["FL"]
    assert fl.redirect is None
    assert fl.bass_hp.fc_hz == 45.0 and fl.bass_hp.role == "protect"
    assert topo.groups["SL"].redirect.targets == (("FL", 0.0),)  # coax bass below 50 Hz to the door woofer


def test_removing_modules_changes_routing(full_install):
    reg = full_install.registry
    for slot in ("CENTER_DASH", "ROOF_RL", "ROOF_RR", "HEADREST_DRIVER_L"):
        reg.detach(slot)
    topo = solve_topology(reg, full_install.vehicle)
    assert topo.routing["C"] == (("FL", -3.0), ("FR", -3.0))
    assert topo.routing["TBL"] == (("BL", -3.0),)
    assert "HR_driver_L" not in topo.virtual_channels
    assert "HR_driver_R" in topo.virtual_channels


def test_missing_tweeter_is_reported(full_install):
    full_install.registry.detach("FL_PILLAR")
    topo = solve_topology(full_install.registry, full_install.vehicle)
    assert [t.kind for t in topo.groups["FL"].tiers] == ["woofer", "midrange"]
    assert "reduced-hf" in codes(topo)


def test_nothing_in_front_is_an_error(sedan):
    reg = ModuleRegistry(sedan)
    reg.attach("RL_DOOR", make_descriptor("coax2way", 50, 20000, 45))
    topo = solve_topology(reg, sedan)
    assert {"FL", "FR", "C"} <= set(topo.dropped)
    assert "channel-dropped" in codes(topo, "error")


def test_unsigned_module_runs_in_generic_mode(sedan):
    reg = ModuleRegistry(sedan)
    issues = reg.attach("FL_DOOR_LOW", make_descriptor("woofer", 45, 5000, 40, signed=False))
    assert any(i.code == "generic-mode" for i in issues)
    module = reg.installed()[0]
    assert module.generic_mode
    assert module.hp_min_hz == pytest.approx(40 * 2 ** 0.5)
    assert module.trim_db == -3.0


def test_wrong_kind_for_slot_warns(sedan):
    reg = ModuleRegistry(sedan)
    issues = reg.attach("FL_PILLAR", make_descriptor("woofer", 45, 5000, 40))
    assert any(i.code == "kind-not-allowed" for i in issues)


def test_unknown_slot_raises(sedan):
    with pytest.raises(KeyError):
        ModuleRegistry(sedan).attach("GLOVEBOX", make_descriptor("tweeter", 1500, 20000, 1600))


def test_hash_depends_on_models_and_slots_not_units_or_order(sedan):
    def build(order, tweeter_model="TW"):
        reg = ModuleRegistry(sedan)
        mods = {
            "FL_DOOR_LOW": make_descriptor("woofer", 45, 5000, 40, model="WF"),
            "FL_PILLAR": make_descriptor("tweeter", 1500, 20000, 1600, model=tweeter_model),
        }
        for slot in order:
            reg.attach(slot, mods[slot])  # fresh UUIDs every time
        return solve_topology(reg, sedan).hash

    a = build(["FL_DOOR_LOW", "FL_PILLAR"])
    b = build(["FL_PILLAR", "FL_DOOR_LOW"])
    c = build(["FL_DOOR_LOW", "FL_PILLAR"], tweeter_model="TW-2")
    assert a == b
    assert a != c


def test_group_order_puts_redirect_sources_first(full_install):
    topo = solve_topology(full_install.registry, full_install.vehicle)
    order = topo.group_order()
    for name, plan in topo.groups.items():
        if plan.redirect:
            for target, _ in plan.redirect.targets:
                assert order.index(name) < order.index(target)
    assert order[-1] == "LFE"
