"""Real measurement chain against a simulated sound card with known answers."""

from __future__ import annotations

import numpy as np
import pytest

from ics_core.fieldmeasure import FieldMeasurement, SimulatedIO, demo_io, load_mic_cal, to_measurement_set


@pytest.fixture(scope="module")
def result():
    io = demo_io(2, seed=3)
    return io, FieldMeasurement(io).run([0, 1], repeats=2)


def test_checks_pass_and_relative_arrival_is_right(result):
    io, res = result
    assert res.passed, res.checks
    rel = res.relative_arrival_ms()
    assert abs(rel[0]) < 0.021 and abs(rel[1] - 0.3) < 0.021          # one sample at 48 kHz
    assert len(set(io.latencies)) > 1                                    # latency changed between takes


def test_harmonics_match_theory(result):
    io, res = result
    from scipy.signal import freqz

    i = int(np.argmin(abs(res.freqs - 1000)))
    A = 10 ** (-12 / 20)
    H = np.abs(freqz(io.irs[0], worN=[res.freqs[i], 2 * res.freqs[i], 3 * res.freqs[i]], fs=48000)[1])
    fund = H[0] * (1 + 0.75 * io.a3 * A * A)            # the cubic term also adds to the fundamental
    # each harmonic is shaped by the speaker's response at its own frequency
    assert res.channels[0].harmonics_db[2][i] == pytest.approx(20 * np.log10(io.a2 * A / 2 * H[1] / fund), abs=1.0)
    assert res.channels[0].harmonics_db[3][i] == pytest.approx(20 * np.log10(io.a3 * A * A / 4 * H[2] / fund), abs=1.0)


def test_no_timing_reference_shows_latency_spread():
    res = FieldMeasurement(demo_io(2, seed=1), timing="none").run([0], repeats=3, linearity=False)
    assert np.ptp(res.channels[0].arrival_ms) > 1.0


def test_loopback_gives_absolute_arrival():
    io = demo_io(3, loopback=2, seed=2)
    res = FieldMeasurement(io, timing="loopback", loopback_out=2).run([0, 1], repeats=1, linearity=False)
    rel = res.relative_arrival_ms()
    assert 0.9 < rel[0] < 1.1 and 1.2 < rel[1] < 1.4


def test_agc_fails_linearity():
    io = demo_io(1, seed=1)
    res = FieldMeasurement(SimulatedIO(io.irs, agc=True, seed=1)).run([0], repeats=1)
    assert res.linearity_db > 3 and not res.passed


def test_mic_cal_file_parsing(tmp_path):
    p = tmp_path / "cal.txt"
    p.write_text('"Sens Factor =-1.23dB, AGain =18dB, SERNO: 7001234"\n* Freq(Hz) SPL(dB) Phase\n'
                 "20.0\t-2.0\t0\n1000\t0.0\t0\n20000\t3.0\t0\n", encoding="utf-8")
    cal = load_mic_cal(p)
    assert cal.sens_db == -1.23 and cal.serial == "7001234"
    assert cal.correction_db(np.array([10.0, 1000.0, 40000.0])) == pytest.approx([-2.0, 0.0, 3.0])


def test_hand_off_to_calibration(result):
    _, res = result
    ms = to_measurement_set(res, {0: "FL", 1: "FR"})
    assert ms.H["FL"].shape == (1, len(ms.freqs))
    assert ms.arrival_s["FR"][0] - ms.arrival_s["FL"][0] == pytest.approx(0.0003, abs=2.1e-5)
