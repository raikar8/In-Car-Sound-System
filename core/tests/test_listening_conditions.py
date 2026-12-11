"""Listening conditions: measured heads (SOFA), headphone correction, loudness, driving noise."""

from __future__ import annotations

import numpy as np
import pytest

from ics_core import iso226
from ics_core import roadnoise as R
from ics_core.binaural import HeadModel, _sphere
from ics_core.dsp import low_shelf, response
from ics_core.engine.cascade import SwitchableCascade
from ics_core.headphones import Band, HeadphoneProfile, parse_parametric, shelf_q
from ics_core.hrtf import SofaHead, write_sofa

AUTOEQ_SAMPLE = """Preamp: -5.1 dB
Filter 1: ON LSC Fc 105 Hz Gain -3.0 dB Q 0.70
Filter 2: ON PK Fc 6430 Hz Gain -4.2 dB Q 0.97
Filter 3: OFF PK Fc 1000 Hz Gain 9.0 dB Q 1.00
Filter 4: ON HS Fc 10000 Hz Gain -5.4 dB Q 0.70
"""


def test_parametric_text_is_parsed():
    bands, pre = parse_parametric(AUTOEQ_SAMPLE)
    assert pre == -5.1
    assert [b.kind for b in bands] == ["LSC", "PK", "HSC"]          # OFF lines are skipped, HS is an alias
    assert bands[1] == Band("PK", 6430.0, -4.2, 0.97)


def test_shelf_with_q_matches_the_cookbook_shelf():
    f = np.geomspace(20, 20000, 64)
    a = response([shelf_q(120, -6, 1 / np.sqrt(2), 48000, high=False)], f, 48000)
    b = response([low_shelf(120, -6, 48000)], f, 48000)
    assert np.allclose(a, b)


def test_profile_response_includes_the_preamp():
    p = HeadphoneProfile("x", "x", "harman", [Band("PK", 1000, 6, 1)], -6.0)
    assert p.response_db(np.array([1000.0]))[0] == pytest.approx(0.0, abs=0.01)
    assert p.gain() == pytest.approx(10 ** (-6 / 20))


def test_iso226_reproduces_the_phon_at_1khz():
    for phon in (20, 40, 60, 80):
        assert iso226.spl_at_table(phon)[list(iso226.FREQS).index(1000)] == pytest.approx(phon, abs=0.1)


def test_loudness_compensation_shape_and_limits():
    f = np.array([31.5, 100, 1000])
    assert np.allclose(iso226.compensation_db(f, 0), 0)
    c = iso226.compensation_db(f, -30)
    assert c[0] > c[1] > 0 and abs(c[2]) < 0.1                    # more bass lift the lower you go, none at 1 kHz
    assert np.all(iso226.compensation_db(np.geomspace(20, 20000, 50), -10) <= 10)
    eq = iso226.design(-25)
    assert eq.max_error_db <= 1.0 and len(eq.sections) == 5


def test_switchable_cascade_bypass_and_switch():
    sc = SwitchableCascade()
    x = np.random.default_rng(1).standard_normal((2, 256))
    assert sc.process(x) is x                                     # bypass: untouched
    sc.set(iso226.design(-20).sos())
    y = sc.process(x)
    assert y.shape == x.shape and np.isfinite(y).all() and not sc.bypass
    sc.set(None)
    sc.process(x)
    assert sc.bypass and sc.process(x) is x
    sc.set(iso226.design(-20).sos())
    sc.process(x)
    assert sc.process(np.ones((3, 64))).shape == (3, 64)           # more rows: state resets


def test_road_noise_is_silent_until_enabled():
    rn = R.RoadNoise(seconds_pow2=14)
    rn.set(speed_kmh=100)
    assert not rn.active and not rn.read(256).any()
    rn.set(enabled=True)
    assert rn.active and rn.read(256).any()
    with pytest.raises(ValueError):
        rn.set(cabin="bus")


def test_road_noise_levels():
    assert R.spectrum(100, "typical").laeq == pytest.approx(67.0, abs=0.01)
    assert R.spectrum(100, "quiet").laeq == pytest.approx(63.0, abs=0.01)
    assert R.laeq(130) > R.laeq(100) > R.laeq(50)
    # wind grows faster than road noise
    lo, hi = R.spectrum(50), R.spectrum(150)
    assert (hi.by_source["wind"] - lo.by_source["wind"]).mean() > (hi.by_source["road"] - lo.by_source["road"]).mean()


def test_speed_volume_is_zero_in_town():
    assert R.speed_volume_offset_db(25) == 0
    assert R.speed_volume_offset_db(120, amount=0) == 0
    assert 0 < R.speed_volume_offset_db(120) <= 12


def _model_sofa(path, swap_receivers=False):
    import h5py

    hm = HeadModel(diffuse_field_eq=False)
    car = _sphere(300)
    f = np.fft.rfftfreq(256, 1 / 48000)
    ir = np.roll(np.fft.irfft(hm.response(car, f), 256), 32, axis=-1)
    if swap_receivers:
        ir = ir[:, ::-1]
    write_sofa(path, car * np.array([1.0, -1.0, 1.0]), ir)
    if swap_receivers:                                               # receiver 0 = right ear in this file
        with h5py.File(path, "r+") as fh:
            fh["ReceiverPosition"][...] = np.array([[[0], [-0.09], [0]], [[0], [0.09], [0]]], dtype=float)
    return car


@pytest.mark.parametrize("swap", [False, True])
def test_sofa_left_is_left(tmp_path, swap):
    _model_sofa(tmp_path / "m.sofa", swap)
    sh = SofaHead(tmp_path / "m.sofa", diffuse_field_eq=False)
    f = np.fft.rfftfreq(512, 1 / 48000)
    h = sh.response(np.array([[0.0, 1.0, 0.0], [0.0, -1.0, 0.0]]), f)
    band = (f > 2000) & (f < 8000)
    p = np.mean(np.abs(h[..., band]) ** 2, axis=-1)                  # (direction, ear)
    assert p[0, 1] > 3 * p[0, 0] and p[1, 0] > 3 * p[1, 1]          # right source -> right ear, left -> left


def test_sofa_head_turns_with_yaw(tmp_path):
    car = _model_sofa(tmp_path / "m.sofa")
    sh = SofaHead(tmp_path / "m.sofa", yaw_deg=90)                   # facing right: a source on the right is in front
    i = sh.nearest(np.array([[0.0, 1.0, 0.0]]))[0]
    assert np.argmax(car @ np.array([1.0, 0.0, 0.0])) == i
    assert sh.key != SofaHead(tmp_path / "m.sofa").key


def test_non_hrir_sofa_is_refused(tmp_path):
    import h5py

    path = tmp_path / "x.sofa"
    with h5py.File(path, "w") as fh:
        fh.attrs["SOFAConventions"] = np.bytes_("SingleRoomDRIR")
    with pytest.raises(ValueError):
        SofaHead(path)
