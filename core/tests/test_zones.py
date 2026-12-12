"""Personal sound zones: filter design, contrast, the engine graph and the second programme."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ics_core import zones as Z
from ics_core.engine.processor import GraphProcessor, check_protection
from ics_core.hub import Hub
from ics_core.sim import channel_to_outputs

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

pytestmark = pytest.mark.slow       # builds the cabin transfer functions of 16 speakers


@pytest.fixture(scope="module")
def hub():
    return Hub(EXAMPLES / "installs" / "sedan-full.yaml", seed=0, cache_dir=EXAMPLES.parent / "out" / "cache",
               render_irs=False)


@pytest.fixture(scope="module")
def plant(hub):
    return Z.Plant(hub)


@pytest.fixture(scope="module")
def driver(hub, plant):
    return Z.design(hub, "driver", plant=plant)


def test_fade_covers_the_control_band_only():
    f = np.array([20.0, 56.0, 80.0, 400.0, 1600.0, 2300.0, 8000.0])
    w = Z._fade(f)
    assert w[0] == 0 and w[-1] == 0 and w[3] == 1
    assert w[2] == pytest.approx(1) and w[4] == pytest.approx(1) and 0 <= w[1] < 0.01


def test_third_octave_smooth_keeps_a_constant_and_averages_a_step():
    f = np.linspace(0, 24000, 2049)
    assert np.allclose(Z._third_octave_smooth(f, np.full(len(f), 3.0)), 3.0)
    step = (f > 1000).astype(float)
    s = Z._third_octave_smooth(f, step)
    assert s[np.argmin(abs(f - 500))] == 0 and s[np.argmin(abs(f - 4000))] == 1 and 0 < s[np.argmin(abs(f - 1000))] < 1


def test_own_speakers_are_near_the_head_and_never_subwoofers(hub):
    own = Z.own_speakers(hub, "driver")
    assert "HEADREST_DRIVER_L" in own and "HEADREST_DRIVER_R" in own
    assert not any(hub.modules[s].kind == "subwoofer" for s in own)
    assert not any("PASSENGER" in s for s in own)


def test_zone_beats_the_seats_own_speakers_and_keeps_the_tunes_level(hub, plant, driver):
    ev = Z.evaluate(hub, driver, conditions=("forward",))
    n = ev["nominal"]
    assert Z.band_mean(n["zone"], 100, 1250) >= 18
    assert Z.band_mean(ev["forward"]["zone"], 100, 1250) >= Z.band_mean(ev["forward"]["own"], 100, 1250) + 6
    assert Z.band_mean(n["tune"], 100, 1250) < 6                      # without zones every seat hears it
    b = n["zone"]["bands"]
    lvl = (n["zone"]["brightDb"] - n["tune"]["brightDb"])[(b >= 100) & (b <= 8000)]
    assert np.max(np.abs(lvl)) <= 3
    assert driver["effortDb"] <= Z.EFFORT_MAX_DB
    assert driver["taps"].shape == (len(plant.slots), Z.TAPS)


def test_zone_graph_plays_the_filters_and_passes_protection(hub, plant, driver):
    base = hub.state.graphs["calibrated"]
    g = Z.zone_graph(base, Z.zone_list("seat", {"driver": driver}, "driver", {}))
    assert check_protection(g) == []
    subs = [o for o in g["outputs"] if hub.modules[o["slot"]].kind == "subwoofer"]
    assert subs and all(o["src"] == "g:SILENT" for o in subs)
    f = np.array([150.0, 700.0, 3000.0])
    H = channel_to_outputs(g, "FL", f, "driver")
    i = driver["slots"].index("HEADREST_DRIVER_R")
    fir = np.exp(-2j * np.pi * np.outer(f, np.arange(Z.TAPS)) / Z.FS) @ driver["taps"][i]
    assert np.allclose(H["o:HEADREST_DRIVER_R"], Z.MAIN["FL"] * fir)
    # The processor runs the same impulse response.
    p = GraphProcessor(g, "driver")
    x = np.zeros((len(p.channels), 4096))
    x[p.channels.index("FL"), 0] = 1.0
    y = np.concatenate([p.process(x[:, k:k + 512]) for k in range(0, 4096, 512)], axis=1)
    j = p.output_ids.index("o:HEADREST_DRIVER_R")
    assert np.allclose(y[j, :Z.TAPS], Z.MAIN["FL"] * driver["taps"][i], atol=1e-12)
    assert base["edges"] and base["virtualChannels"] == hub.state.graphs["calibrated"]["virtualChannels"]  # base untouched


def test_two_programmes_add_a_channel_and_a_source(hub, plant, driver):
    other = Z.design(hub, "passenger", plant=plant)
    g = Z.zone_graph(hub.state.graphs["calibrated"], Z.zone_list("split", {"driver": driver, "passenger": other}, "driver", {}))
    assert Z.SECOND in g["virtualChannels"] and {"g:ZONE0", "g:ZONE1"} <= set(g["busOrder"])
    assert check_protection(g) == []

    class _Src:
        upmix = "kept"

        def read(self, n):
            return {"FL": np.ones(n), "FR": np.ones(n)}

    class _Voice:
        def read(self, n):
            return {"FL": np.full(n, 2.0), "FR": np.full(n, 2.0)}

    s = Z.SecondProgramme(_Src(), _Voice())
    d = s.read(4)
    assert set(d) == {"FL", "FR", Z.SECOND} and d[Z.SECOND][0] == 2.0 and s.upmix == "kept"
    with pytest.raises(ValueError):
        Z.zone_list("stadium", {}, "driver", {})
