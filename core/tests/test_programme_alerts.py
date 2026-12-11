"""Upmixer, object renderer, multichannel/Dolby files and the alert mixer."""

from __future__ import annotations

import math

import numpy as np
import pytest

from ics_core.engine.alerts import KINDS, AlertMixer, OutputInfo, choose_outputs, synth
from ics_core.engine.upmix import LATENCY, SpatialUpmix
from ics_core.media import BIT, labels_for, layout_name, load, to_bed, wav_channel_mask, write_wav
from ics_core.objects import LAYOUTS, AudioObject, ObjectSource, Scene, pan_gains, render

FS = 48000


def _run(u, L, R, block=512):
    outs = [u(L[i:i + block], R[i:i + block]) for i in range(0, len(L), block)]
    return {k: np.concatenate([o[k] for o in outs]) for k in outs[0]}


def test_upmix_off_is_a_pure_delay_for_any_block_size():
    rng = np.random.default_rng(0)
    L, R = rng.standard_normal((2, 76800))           # a whole number of 512, 300 and 1024 blocks
    for block, lat in ((512, LATENCY), (300, LATENCY + 256), (1024, LATENCY)):
        u = SpatialUpmix(FS, 0.0, 0.0)
        o = _run(u, L, R, block)
        assert u.latency == lat
        assert np.max(np.abs(o["FL"][lat:] - L[:-lat])) < 1e-12
        assert np.max(np.abs(o["FR"][lat:] - R[:-lat])) < 1e-12
        assert all(not np.any(v) for k, v in o.items() if k not in ("FL", "FR"))


def test_upmix_sends_mono_to_centre_and_hard_left_to_fl():
    x = np.random.default_rng(1).standard_normal(48000)
    o = _run(SpatialUpmix(FS), x, x)
    e = {k: float(np.mean(v[24000:] ** 2)) for k, v in o.items()}
    assert e["C"] > 30 * (e["FL"] + e["FR"])
    o = _run(SpatialUpmix(FS), x, 0 * x)
    e = {k: float(np.mean(v[24000:] ** 2)) for k, v in o.items()}
    assert e["FL"] > 0.99 * sum(e.values())


@pytest.mark.parametrize("layout", list(LAYOUTS))
def test_pan_gains_are_constant_power_and_exact_at_speakers(layout):
    rng = np.random.default_rng(2)
    for p in rng.uniform(-1, 1, size=(100, 3)):
        g = pan_gains((p[0], p[1], abs(p[2])), layout)
        assert sum(v * v for v in g.values()) == pytest.approx(1.0, abs=1e-12)
    for name, pos in LAYOUTS[layout].items():
        assert pan_gains(pos, layout)[name] == pytest.approx(1.0)


def test_height_falls_back_to_the_ear_layer_without_top_speakers():
    g = pan_gains((-1, 1, 1), "7.1")
    assert g["FL"] == pytest.approx(1.0)


def test_moving_object_glides_without_jumps():
    n = 48000
    obj = AudioObject("o", np.ones(n, dtype=np.float32), [(0, -1, 1, 0), (1.0, 1, 1, 0)])
    sc = Scene(FS, n, {}, [obj])
    src = ObjectSource(sc, "2.0")
    fl = np.concatenate([src.read(512)["FL"] for _ in range(n // 512)])
    assert np.max(np.abs(np.diff(fl))) < 0.01            # no step larger than a smooth ramp
    assert fl[0] == pytest.approx(1.0, abs=0.01) and fl[-1] < 0.05


def test_bed_channels_missing_from_a_layout_are_rendered_not_dropped():
    x = np.random.default_rng(3).standard_normal(4800).astype(np.float32)
    out, _ = render(Scene(FS, 4800, {"TBL": x}, []), "5.1", 0, 4800)
    assert sum(float(np.mean(v ** 2)) for v in out.values()) == pytest.approx(float(np.mean(x.astype(float) ** 2)), rel=1e-6)


def test_wav_channel_mask_round_trip(tmp_path):
    order = ("FL", "FR", "C", "LFE", "BL", "BR", "SL", "SR", "TFL", "TFR", "TBL", "TBR")
    data = np.arange(12)[:, None] * np.ones((12, 64)) / 20
    p = tmp_path / "714.wav"
    write_wav(p, data, FS, sum(BIT[c] for c in order))
    assert labels_for(12, wav_channel_mask(p)) == list(order)
    d, labels, info = load(p, FS)
    assert info.layout == "7.1.4" and np.allclose(d[:, 0], np.arange(12) / 20, atol=1e-7)


def test_51_surrounds_land_on_the_side_channels():
    labels = labels_for(6, 0x3F)                         # FL FR C LFE BL BR (the "back" 5.1 mask)
    bed, notes = to_bed(np.ones((6, 4)), labels)
    assert {"SL", "SR"} <= set(bed) and not {"BL", "BR"} & set(bed) and notes
    assert layout_name(["FL", "FR"]) == "stereo" and layout_name(labels) == "5.1"


def test_alert_sounds_follow_iso_15006_bands():
    for k in KINDS:
        y = synth(k, FS)
        S = np.abs(np.fft.rfft(y)) ** 2
        f = np.fft.rfftfreq(len(y), 1 / FS)
        inside = S[(f >= 200) & (f <= 8000)].sum() / S.sum()
        assert inside > 0.95, k
        peak = f[np.argmax(S)]
        assert 400 <= peak <= 2000 or k == "nav", (k, peak)   # nav is speech: formants spread wider


def _outs():
    return [OutputInfo("o:FL", "midrange", 200, 8000, 150, (1.6, -0.7, 0.9)),
            OutputInfo("o:FR", "midrange", 200, 8000, 150, (1.6, 0.7, 0.9)),
            OutputInfo("o:TW", "tweeter", 2000, 20000, 2500, (1.4, -0.6, 1.0)),
            OutputInfo("o:SUB", "subwoofer", 20, 120, 0, (-1.5, 0, 0.5))]


def test_alert_routing_moves_when_speakers_go():
    ear = (0.5, -0.37, 1.1)
    assert choose_outputs(_outs(), "driver", ear)[0] == ["o:FL"]
    assert choose_outputs(_outs(), "driver", ear, {"o:FL"})[0] == ["o:FR"]
    ids, why = choose_outputs(_outs(), "driver", ear, {"o:FL", "o:FR"})
    assert ids == ["o:TW"] and "fallback" in why          # some sound beats none
    assert choose_outputs(_outs(), "left", ear)[0] == ["o:FL"] and choose_outputs(_outs(), "right", ear)[0] == ["o:FR"]


def test_safety_warning_preempts_and_prompt_repeats():
    m = AlertMixer(FS)
    m.configure(_outs(), (0.5, -0.37, 1.1))
    ids = [o.id for o in _outs()]
    m.trigger("nav")
    for _ in range(10):
        m.process(ids, 512)
    m.trigger("collision", side="left")
    duck, _ = m.process(ids, 512)
    st = m.status()
    assert {p["id"]: p["state"] for p in st["playing"]} == {"nav": "held", "collision": "playing"}
    assert 20 * math.log10(duck[-1]) < -25
    for _ in range(400):
        m.process(ids, 512)
    texts = [e["text"] for e in m.status()["events"]]
    assert any("repeated" in t for t in texts) and texts[-1] == "Navigation prompt finished"
    assert m.status()["musicDuckDb"] == 0.0


def test_bad_alert_side_is_rejected():
    with pytest.raises(ValueError):
        AlertMixer(FS).trigger("collision", side="up")
