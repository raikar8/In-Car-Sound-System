import json

import numpy as np
import pytest

from ics_core.cli import main
from ics_core.graph import build_graph, dumps
from ics_core.registry import ModuleRegistry
from ics_core.sim import summed_response
from ics_core.topology import solve_topology
from ics_core.tune import SPEED_OF_SOUND_M_S, safe_default_tune
from ics_core.vehicle import distance

from conftest import EXAMPLES, make_descriptor

FREQS = np.geomspace(20, 20000, 600)
BAND = (FREQS >= 150) & (FREQS <= 16000)


def solved(install):
    topo = solve_topology(install.registry, install.vehicle)
    tune = safe_default_tune(topo, install.vehicle)
    return topo, tune, build_graph(topo, tune)


@pytest.mark.parametrize("fixture", ["full_install", "basic_install"])
def test_every_channel_sums_flat(fixture, request):
    """Crossovers, bass redirects and phase matching: each channel's outputs sum to ~0 dB."""
    topo, _, graph = solved(request.getfixturevalue(fixture))
    for ch in topo.virtual_channels:
        if ch == "LFE" or topo.routing[ch] != ((ch, 0.0),):
            continue
        mag = 20 * np.log10(np.abs(summed_response(graph, ch, FREQS)))
        assert mag[BAND].min() > -0.5 and mag[BAND].max() < 0.05, ch


def test_narrow_overlap_lr8_group_sums_flat(sedan):
    reg = ModuleRegistry(sedan)
    reg.attach("FL_DOOR_LOW", make_descriptor("woofer", 45, 3000, 40))
    reg.attach("FL_PILLAR", make_descriptor("tweeter", 2500, 20000, 2400))
    topo = solve_topology(reg, sedan)
    assert topo.groups["FL"].crossovers[0].order == 8
    graph = build_graph(topo, safe_default_tune(topo, sedan))
    mag = 20 * np.log10(np.abs(summed_response(graph, "FL", FREQS)))
    high = FREQS >= 1000  # around the LR8 crossover
    assert np.abs(mag[high]).max() < 0.01
    assert np.abs(mag[BAND]).max() < 0.1  # residual from the woofer's 45 Hz protection high-pass


def test_safe_default_aligns_arrivals_and_never_boosts(full_install):
    topo, tune, _ = solved(full_install)
    vehicle, fs = full_install.vehicle, tune.sample_rate
    for preset, per_out in tune.presets.items():
        ref = vehicle.preset_reference(preset)
        arrivals = []
        for out in topo.outputs:
            d = distance(vehicle.slots[out.slot].pos, ref) + out.module.descriptor.acoustic_offset_mm / 1000
            t = d / SPEED_OF_SOUND_M_S + (out.module.descriptor.latency_samples + per_out[out.slot].delay_samples) / fs
            arrivals.append(t)
        assert max(arrivals) - min(arrivals) <= 1 / fs, preset
        assert min(o.delay_samples for o in per_out.values()) == 0
        assert max(o.gain_db for o in per_out.values()) <= 0.0


def test_driver_preset_delays_the_near_side_more(full_install):
    _, tune, _ = solved(full_install)
    drv = tune.presets["driver"]
    assert drv["FL_PILLAR"].delay_samples > drv["FR_PILLAR"].delay_samples


def test_graph_is_deterministic(full_install):
    assert dumps(solved(full_install)[2]) == dumps(solved(full_install)[2])


def test_tune_for_another_topology_is_rejected(full_install, basic_install):
    topo_full, _, _ = solved(full_install)
    _, tune_basic, _ = solved(basic_install)
    with pytest.raises(ValueError, match="tune is for topology"):
        build_graph(topo_full, tune_basic)


def test_tone_controls_appear_in_master(full_install):
    topo, tune, _ = solved(full_install)
    tune.tone = type(tune.tone)(bass_db=4.0, treble_db=-2.0)
    graph = build_graph(topo, tune)
    assert [s["type"] for s in graph["master"]["filters"]] == ["low-shelf", "high-shelf"]
    f = np.array([40.0, 1000.0, 16000.0])
    flat = build_graph(topo, safe_default_tune(topo, full_install.vehicle))
    delta = 20 * np.log10(np.abs(summed_response(graph, "FL", f)) / np.abs(summed_response(flat, "FL", f)))
    assert delta[0] > 3.0 and abs(delta[1]) < 0.5 and delta[2] < -1.5


def test_cli_writes_graph(tmp_path, capsys):
    out = tmp_path / "graph.json"
    rc = main(["solve", str(EXAMPLES / "installs" / "sedan-full.yaml"), "--remove", "CENTER_DASH", "--graph", str(out)])
    assert rc == 0
    graph = json.loads(out.read_text(encoding="utf-8"))
    assert graph["schema"] == "ics.graph/1"
    assert "o:CENTER_DASH" not in {o["id"] for o in graph["outputs"]}
    assert "C -> FL -3 dB, FR -3 dB" in capsys.readouterr().out
