"""Stereo imaging model: published localization data, precedence, centring, the listening test."""

from __future__ import annotations

import numpy as np
import pytest

from ics_core import imaging as I
from ics_core.binaural import HeadModel
from ics_core.listening import ImageTest

F = np.fft.rfftfreq(8192, 1 / 48000)


@pytest.fixture(scope="module")
def head():
    return HeadModel()


@pytest.fixture(scope="module")
def loc(head):
    return I.localizer(head, F)


def _speaker(head, az_deg, gain_db=0.0, delay_s=0.0, dist=2.0):
    fw, rt, _ = head.axes()
    a = np.radians(az_deg)
    d = np.cos(a) * fw + np.sin(a) * rt
    return head.response(d[None, :], F)[0] * 10 ** (gain_db / 20) * np.exp(-2j * np.pi * F * (dist / 343 + delay_s))[None, :] / dist


def test_single_source_is_heard_where_it_is(head, loc):
    for az in (-60, -30, -10, 0, 15, 45, 60):
        assert abs(loc.locate(_speaker(head, az)).azimuth_deg - az) < 3


@pytest.mark.parametrize("frac,db,ms", I.PHANTOM_SHIFT)
def test_stereo_pair_follows_published_curve(head, loc, frac, db, ms):
    level, _ = I.precedence_sum({"L": _speaker(head, -30, db / 2), "R": _speaker(head, 30, -db / 2)}, F)
    time_, _ = I.precedence_sum({"L": _speaker(head, -30), "R": _speaker(head, 30, 0.0, ms)}, F)
    assert abs(loc.locate(level).azimuth_deg + 30 * frac) <= 4
    assert abs(loc.locate(time_).azimuth_deg + 30 * frac) <= 4
    centre, _ = I.precedence_sum({"L": _speaker(head, -30), "R": _speaker(head, 30)}, F)
    assert abs(loc.locate(centre).azimuth_deg) < 1


def test_trading_curve_and_precedence():
    assert I.equivalent_level_db(0) == 0 and I.equivalent_level_db(0.48e-3) == pytest.approx(6.5)
    assert I.equivalent_level_db(5e-3) == 18.0 and I.equivalent_level_db(-0.23e-3) == pytest.approx(3.0)
    head = HeadModel()
    late = _speaker(head, 30, 0.0, 2e-3)
    _, lags = I.precedence_sum({"L": _speaker(head, -30), "R": late}, F)
    assert lags["L"] == 0 and lags["R"] == pytest.approx(2e-3, abs=1e-4)


def test_lateral_angle():
    assert I.lateral_deg((0, 0, 1), (1, 0, 1)) == pytest.approx(0)
    assert I.lateral_deg((0, 0, 1), (1, -1, 1)) == pytest.approx(-45)
    assert I.lateral_deg((0, 0, 1), (0, 1, 2)) == pytest.approx(45)          # above and to the right


def test_upmix_feeds_measure_the_real_upmix():
    st = I.upmix_feeds(F, "stereo")
    assert set(st) == {"FL", "FR"}
    sp = I.upmix_feeds(F, "spatial", 1.0, 0.7, seconds=1.5)
    band = (F > 300) & (F < 4000)
    rms = {k: float(np.sqrt(np.mean(np.abs(v[band]) ** 2))) for k, v in sp.items()}
    assert rms["C"] > 1.2 and rms["FL"] < 0.2                # a centred source goes to the centre speaker


def test_apply_centring_touches_one_preset_and_the_two_sides():
    g = {"sampleRate": 48000, "outputs": [
        {"id": "o:L", "presets": {"driver": {"delaySamples": 10, "gainDb": 0.0}, "all": {"delaySamples": 10, "gainDb": 0.0}}},
        {"id": "o:R", "presets": {"driver": {"delaySamples": 0, "gainDb": 0.0}, "all": {"delaySamples": 0, "gainDb": 0.0}}}]}
    adj = {"preset": "driver", "delayMs": 0.25, "levelDb": 1.0, "left": ["o:L"], "right": ["o:R"],
           "beforeDeg": -5, "afterDeg": 0, "targetDeg": 0}
    out = I.apply_centring(g, [adj])
    L, R = out["outputs"]
    assert L["presets"]["driver"] == {"delaySamples": 22, "gainDb": -0.5}
    assert R["presets"]["driver"] == {"delaySamples": 0, "gainDb": 0.5}
    assert L["presets"]["all"] == {"delaySamples": 10, "gainDb": 0.0}      # other presets untouched
    assert g["outputs"][0]["presets"]["driver"]["delaySamples"] == 10       # input not modified


def test_image_test_order_answers_and_result():
    conds = [{"id": f"t{i}", "tune": "default", "mode": "stereo", "predictedDeg": p} for i, p in enumerate((-20, 0, 20))]
    t = ImageTest(conds, repeats=2, seed=1)
    assert t.trials == 6
    with pytest.raises(ValueError):
        t.answer(95)
    seen = []
    while not t.done:
        c = t.current()
        seen.append(c["id"])
        t.answer(c["predictedDeg"] + 4)                    # always 4 degrees right of the prediction
    assert all(a != b for a, b in zip(seen, seen[1:]))
    r = t.result()
    assert r["meanAbsDifferenceDeg"] == 4.0 and r["meanRepeatSpreadDeg"] == 0.0 and r["correlation"] == 1.0
    with pytest.raises(ValueError):
        t.answer(0)
