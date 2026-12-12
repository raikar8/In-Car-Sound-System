"""Gain staging, driver protection, loudness matching and blind-test bookkeeping (fast unit tests)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from ics_core.engine.dynamics import PEAK_CEILING_DBFS, OutputDynamics, excursion_sos
from ics_core.listening import BlindTest, binomial_p, needed_for_significance
from ics_core.loudness import k_weighting_power, match_offsets


def _outs(**prot):
    return [{"id": "o:W", "module": {"kind": "woofer", "powerW": 60, "protection": prot}}]


def test_limiter_is_a_pure_delay_below_the_ceiling():
    dyn = OutputDynamics(48000, 512)
    dyn.configure(_outs())
    x = [0.2 * np.sin(2 * np.pi * 1000 * (np.arange(512) + 512 * b) / 48000)[None] for b in range(8)]
    y = np.concatenate([dyn.process(b) for b in x], axis=1)
    assert np.array_equal(y[:, dyn.L:], np.concatenate(x, axis=1)[:, :-dyn.L])


def test_limiter_ceiling_is_exact_on_a_step():
    dyn = OutputDynamics(48000, 512)
    dyn.configure(_outs())
    x = np.zeros((1, 512 * 4))
    x[0, 700:] = 3.0
    y = np.concatenate([dyn.process(x[:, i:i + 512]) for i in range(0, x.shape[1], 512)], axis=1)
    assert np.max(np.abs(y)) <= 10 ** (PEAK_CEILING_DBFS / 20) + 1e-12
    assert np.max(np.abs(y)) > 10 ** (PEAK_CEILING_DBFS / 20) * 0.999      # and it is not over-cautious


def test_excursion_model_is_flat_below_resonance_and_falls_above():
    sos = excursion_sos(40.0, 0.707, 48000)
    from scipy.signal import sosfreqz
    w, h = sosfreqz(sos, worN=[5, 40, 400], fs=48000)
    db = 20 * np.log10(np.abs(h))
    assert abs(db[0]) < 0.1 and abs(db[1] + 3.0) < 0.2 and db[2] < -38   # 12 dB/octave above fs


def test_excursion_limit_holds_on_a_loud_low_sine():
    prot = {"xmaxMm": 10, "fsHz": 40, "qtc": 0.707, "excursionMmAtFullScale": 20, "ratedPowerW": 1e6, "ampPowerW": 1}
    dyn = OutputDynamics(48000, 512)
    dyn.configure(_outs(**prot))
    t = np.arange(48000) / 48000
    x = 0.9 * np.sin(2 * np.pi * 25 * t)[None]
    y = np.concatenate([dyn.process(x[:, i:i + 512]) for i in range(0, 47616, 512)], axis=1)
    from scipy.signal import sosfilt
    xmm = np.abs(sosfilt(excursion_sos(40, 0.707, 48000), y[0])) * 20
    assert np.max(xmm[4800:]) <= 10.0
    st = dyn.status()["o:W"]
    assert st.gain_reduction_db > 1 or st.bass_cut_db > 1        # the limiter or the dynamic bass EQ acted


def test_outputs_keep_their_state_when_the_list_changes():
    dyn = OutputDynamics(48000, 512)
    dyn.configure(_outs(ratedPowerW=10, ampPowerW=1000))
    for _ in range(50):
        dyn.process(np.full((1, 512), 0.5))
    hot = dyn.status()["o:W"].coil_load
    dyn.configure(_outs(ratedPowerW=10, ampPowerW=1000) + [{"id": "o:T", "module": {"kind": "tweeter", "powerW": 20}}])
    assert dyn.status()["o:W"].coil_load == hot and dyn.status()["o:T"].coil_load == 0


def test_k_weighting_matches_bs1770_shape():
    db = 10 * np.log10(k_weighting_power(np.array([30.0, 1000.0, 10000.0])))
    assert -9 < db[0] < -7.5 and 0.4 < db[1] < 1.0 and 3.5 < db[2] < 4.5      # RLB high-pass -8.3 dB at 30 Hz; shelf +0.7 dB at 1 kHz


def test_matching_never_boosts():
    off = match_offsets({"a": 3.0, "b": -1.5, "c": 0.0})
    assert off == {"a": -4.5, "b": 0.0, "c": -1.5}
    assert match_offsets({}) == {}


def test_binomial_values_are_exact():
    assert binomial_p(10, 10) == pytest.approx(1 / 1024)
    assert binomial_p(0, 10) == 1.0
    assert binomial_p(8, 10) == pytest.approx(56 / 1024)
    assert needed_for_significance(10) == 9 and needed_for_significance(4) is None


def test_abx_mapping_is_hidden_and_scored():
    bt = BlindTest("abx", ["default", "calibrated"], 6, seed=3)
    assert bt.tune_for("A") == "default" and bt.tune_for("B") == "calibrated"
    pub = bt.public()
    assert "default" not in str(pub) and pub["labels"] == ["A", "B", "X"] and "result" not in pub
    while not bt.done:
        bt.answer("A" if bt.tune_for("X") == "default" else "B")
    r = bt.public()["result"]
    assert r["correct"] == 6 and r["p"] == pytest.approx(1 / 64, rel=3e-3)


def test_preference_counts_the_tunes_not_the_labels():
    bt = BlindTest("preference", ["default", "calibrated", "manual"], 12, seed=9)
    while not bt.done:
        x = next(lbl for lbl in bt.labels if bt.tune_for(lbl) == "calibrated")
        bt.answer(x)
    r = bt.result()
    assert r["counts"]["calibrated"] == 12 and r["favourite"] == "calibrated"
    assert r["p"] == pytest.approx(3 * (1 / 3) ** 12, rel=1e-3)      # Bonferroni: x 3 tunes


@pytest.mark.parametrize("bad", [("abx", ["default"]), ("abx", ["a", "b", "c"]), ("preference", ["a", "a"]), ("nope", ["a", "b"])])
def test_blind_test_rejects_bad_setups(bad):
    with pytest.raises(ValueError):
        BlindTest(bad[0], bad[1], 5)


def test_answers_after_the_end_are_refused():
    bt = BlindTest("abx", ["a", "b"], 1, seed=1)
    bt.answer("A")
    with pytest.raises(ValueError):
        bt.answer("B")
    assert math.isclose(bt.result()["p"], 0.5) or math.isclose(bt.result()["p"], 1.0)
