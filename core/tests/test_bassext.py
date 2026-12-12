"""Small-speaker bass: virtual bass harmonics and the dynamic bass EQ in the protection stage."""

from __future__ import annotations

import numpy as np
import pytest

from ics_core.engine.bassext import COVERED_HZ, VirtualBass, channel_cutoffs
from ics_core.engine.dynamics import OutputDynamics

FS = 48000


def _graph(fmin_by_channel):
    """A minimal graph: one output per channel, fed straight from it, with that module fMin."""
    outs, edges = [], []
    for ch, fmin in fmin_by_channel.items():
        edges.append({"src": f"v:{ch}", "dst": f"g:{ch}", "gainDb": 0.0, "filters": []})
        outs.append({"id": f"o:{ch}", "slot": ch, "src": f"g:{ch}", "filters": [], "eq": [], "polarity": 1,
                     "module": {"fMinHz": fmin}, "presets": {"p": {"delaySamples": 0, "gainDb": 0.0, "eq": []}}})
    return {"sampleRate": FS, "virtualChannels": list(fmin_by_channel), "master": {"filters": []},
            "edges": edges, "busOrder": [f"g:{c}" for c in fmin_by_channel], "outputs": outs, "presets": ["p"]}


def test_only_channels_without_low_speakers_get_virtual_bass():
    g = _graph({"FL": 95.0, "LFE": 25.0})
    assert channel_cutoffs(g) == {"FL": 95.0, "LFE": 25.0}
    vb = VirtualBass(FS)
    vb.configure(g)
    assert vb.cutoffs == {"FL": 95.0} and 25.0 <= COVERED_HZ


def _harm(vb, ch, x):
    return np.concatenate([vb.harmonics(ch, x[i:i + 512]) for i in range(0, len(x), 512)])


def test_harmonics_of_a_low_note_and_nothing_for_a_high_one():
    vb = VirtualBass(FS, level_db=-3.0)
    vb.configure(_graph({"FL": 100.0}))
    t = np.arange(2 * FS) / FS
    h = _harm(vb, "FL", 0.5 * np.sin(2 * np.pi * 50 * t))[FS:]
    spec = np.abs(np.fft.rfft(h * np.hanning(len(h)))) / len(h) * 4
    f = np.fft.rfftfreq(len(h), 1 / FS)
    db = {k: 20 * np.log10(spec[np.argmin(abs(f - 50 * k))] / 0.5) for k in (1, 2, 3, 4)}
    assert db[2] > db[3] > db[4] > -20 and db[1] < -40
    hi = _harm(vb, "FL", 0.5 * np.sin(2 * np.pi * 1000 * t))[FS:]
    assert np.sqrt(np.mean(hi ** 2)) < 1e-4


def test_virtual_bass_off_is_transparent():
    vb = VirtualBass(FS)
    vb.configure(_graph({"FL": 100.0}))
    x = {"FL": np.random.default_rng(0).standard_normal(512)}
    assert vb.process(x)["FL"] is x["FL"]
    vb.enabled = True
    assert not np.array_equal(vb.process(x)["FL"], x["FL"])


def _woofer_outputs():
    prot = {"xmaxMm": 2.5, "fsHz": 90.0, "qtc": 1.0, "excursionMmAtFullScale": 14.0, "ratedPowerW": 1e6, "ampPowerW": 1.0}
    return [{"id": "o:W", "module": {"protection": prot, "powerW": 1e6}}]


@pytest.mark.parametrize("dynamic", [True, False])
def test_quiet_signal_is_bit_exact(dynamic):
    d = OutputDynamics(FS, 512)
    d.dynamic_bass = dynamic
    d.configure(_woofer_outputs())
    x = 0.01 * np.sin(2 * np.pi * 100 * np.arange(512 * 20) / FS)
    y = np.concatenate([d.process(x[None, i:i + 512])[0] for i in range(0, len(x), 512)])
    assert np.array_equal(y[d.L:], x[: len(x) - d.L])
    assert d.status()["o:W"].bass_cut_db == 0.0


def test_loud_bass_is_cut_by_the_shelf_and_recovers():
    d = OutputDynamics(FS, 512)
    d.configure(_woofer_outputs())
    t = np.arange(512 * 40) / FS
    loud = 0.9 * np.sin(2 * np.pi * 100 * t)
    for i in range(0, len(t), 512):
        d.process(loud[None, i:i + 512])
    cut = d.status()["o:W"].bass_cut_db
    assert cut >= 3.0
    quiet = np.zeros(512)
    for _ in range(200):                      # ~2 s of silence: the shelf releases
        d.process(quiet[None, :])
    assert d.status()["o:W"].bass_cut_db == 0.0
