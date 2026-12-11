"""Calibration depth (several subwoofers, linear-phase crossovers, robustness) and the C++ DSP core."""

from __future__ import annotations

import numpy as np
import pytest

from ics_core.calibrate import bass_spread_db
from ics_core.dsp import crossover_biquads
from ics_core.engine import native
from ics_core.engine.processor import GraphProcessor, _Fir
from ics_core.linphase import design_fir, linearize
from ics_core.sim import channel_to_outputs

FS = 48000


def _bq(b):
    return {"b0": b.b0, "b1": b.b1, "b2": b.b2, "a1": b.a1, "a2": b.a2}


def _stage(kind: str, fc: float, order: int = 4) -> dict:
    return {"type": f"lr{order}-{kind}", "role": "xo", "fcHz": fc,
            "biquads": [_bq(b) for b in crossover_biquads(kind, fc, order, FS)]}


def _graph(outputs: dict[str, list[dict]], delay: int = 0) -> dict:
    """One input channel feeding one bus feeding the given outputs."""
    kinds = {"MID": ("midrange", 80.0, 8000.0), "TW": ("tweeter", 1500.0, 20000.0), "SUB": ("subwoofer", 20.0, 200.0)}
    return {
        "schema": "ics.graph/1", "topologyHash": "test", "tune": "test",
        "sampleRate": FS, "presets": ["p"], "virtualChannels": ["FL"], "busOrder": [],
        "master": {"filters": []},
        "edges": [{"src": "v:FL", "dst": "g:FL", "gainDb": 0.0, "filters": []}],
        "outputs": [{"id": f"o:{k}", "slot": k, "src": "g:FL", "filters": v, "eq": [], "polarity": 1,
                     "module": {"kind": kinds[k][0], "hpMinHz": kinds[k][1], "fMinHz": kinds[k][1], "fMaxHz": kinds[k][2]},
                     "presets": {"p": {"gainDb": 0.0, "delaySamples": delay}}} for k, v in outputs.items()],
    }


TWO_WAY = _graph({"MID": [_stage("hp", 80), _stage("lp", 3000)], "TW": [_stage("hp", 3000)], "SUB": [_stage("hp", 22), _stage("lp", 80)]})


# ---- linear-phase crossovers ------------------------------------------------------------------------

def test_linear_phase_pair_sums_to_a_pure_delay():
    h = design_fir([_stage("hp", 3000)], FS, 255) + design_fir([_stage("lp", 3000)], FS, 255)
    d = np.zeros(255)
    d[127] = 1
    assert np.max(np.abs(h - d)) < 1e-9


def test_linearize_replaces_only_high_crossovers_and_keeps_alignment():
    g = linearize(TWO_WAY, min_hz=1000, taps=255)
    by = {o["slot"]: o["filters"] for o in g["outputs"]}
    assert [s["type"] for s in by["MID"]] == ["lr4-hp", "fir-linear-phase"]        # 80 Hz stays IIR
    assert [s["type"] for s in by["TW"]] == ["fir-linear-phase"]
    assert by["SUB"][-1]["type"] == "delay" and by["SUB"][-1]["fir"][-1] == 1.0     # latency match
    assert len(by["SUB"][-1]["fir"]) == 128 and g["linearPhase"]["latencyMs"] == pytest.approx(127 / FS * 1000, abs=1e-3)
    f = np.geomspace(1500, 12000, 200)
    r = channel_to_outputs(g, "FL", f, "p")
    s = r["o:MID"] + r["o:TW"]
    gd = -np.diff(np.unwrap(np.angle(s))) / np.diff(2 * np.pi * f)
    assert np.ptp(gd) * 1000 < 0.05          # flat group delay around the crossover (only the 80 Hz IIR is left)
    assert np.max(np.abs(20 * np.log10(np.abs(s)))) < 0.05


def test_linearize_needs_odd_taps():
    with pytest.raises(ValueError):
        linearize(TWO_WAY, taps=256)


@pytest.mark.parametrize("block", [1, 37, 64, 512, 3000])
def test_fir_stage_is_block_size_independent(block):
    rng = np.random.default_rng(block)
    h = rng.standard_normal(101)
    x = rng.standard_normal(6000)
    f = _Fir(list(h))
    y = np.concatenate([f(x[i:i + block]) for i in range(0, len(x), block)])
    assert np.max(np.abs(y - np.convolve(x, h)[:len(x)])) < 1e-12
    d = _Fir([0.0] * 9 + [1.0])                       # a pure delay is run as a delay line
    y = np.concatenate([d(x[i:i + block]) for i in range(0, len(x), block)])
    assert np.array_equal(y[9:], x[:-9]) and not np.any(y[:9])


def test_processor_with_fir_equals_the_model():
    g = linearize(TWO_WAY)
    n = 1 << 15
    x = np.zeros((1, n))
    x[0, 0] = 1
    p = GraphProcessor(g, "p")
    y = np.concatenate([p.process(x[:, i:i + 500]) for i in range(0, n, 500)], axis=1)
    f = np.fft.rfftfreq(n, 1 / FS)[1:6000]
    m = channel_to_outputs(g, "FL", f, "p")
    for k, oid in enumerate(p.output_ids):
        assert np.max(np.abs(np.fft.rfft(y[k])[1:6000] - m[oid])) < 1e-9


# ---- several subwoofers -----------------------------------------------------------------------------

def test_bass_spread_is_zero_for_identical_seats_and_weighted():
    r = np.ones((4, 10), dtype=complex) * (1 + 1j)
    w = np.full(4, 0.25)
    assert np.allclose(bass_spread_db(r, w), 0)
    r[0] *= 10 ** (6 / 20)                            # one seat 6 dB louder
    assert np.allclose(bass_spread_db(r, w), np.sqrt(0.25 * 4.5 ** 2 + 0.75 * 1.5 ** 2))
    assert np.allclose(bass_spread_db(r, np.array([0, 1 / 3, 1 / 3, 1 / 3])), 0)    # that seat not counted


# ---- C++ core ---------------------------------------------------------------------------------------

needs_native = pytest.mark.skipif(native.available() is not None, reason=f"C++ core unavailable: {native.available()}")


@needs_native
@pytest.mark.parametrize("linear", [False, True])
def test_native_float64_equals_python(linear):
    g = linearize(TWO_WAY) if linear else TWO_WAY
    x = np.random.default_rng(0).standard_normal((1, 5000)) * 0.1
    ref = GraphProcessor(g, "p")
    a = np.concatenate([ref.process(x[:, i:i + 512]) for i in range(0, 5000, 512)], axis=1)
    b = native.NativeProcessor(g, "p", "f64", max_block=32).process(x)
    assert np.max(np.abs(a - b)) <= (1e-15 if linear else 0.0)


@needs_native
def test_error_feedback_fixes_the_low_frequency_fixed_point_problem():
    rep = native.precision_report(TWO_WAY, "p", seconds=1.0, modes=("q8.24", "q8.24-ef", "f32-df1"))
    sub = {m: rows["o:SUB"] for m, rows in rep["modes"].items()}
    assert sub["q8.24-ef"]["errorDb"] < sub["q8.24"]["errorDb"] - 20
    assert sub["q8.24-ef"]["idlePeakDb"] < -120 and sub["f32-df1"]["idlePeakDb"] < -120


@needs_native
def test_native_rejects_bad_arithmetic_and_handles_any_block():
    with pytest.raises(ValueError):
        native.NativeProcessor(TWO_WAY, "p", "q3.13")
    p = native.NativeProcessor(TWO_WAY, "p", "q8.24-ef", max_block=64)
    y = p.process(np.zeros((1, 1000)))                # more than max_block: split inside
    assert y.shape == (3, 1000) and not np.any(y)


@needs_native
def test_engine_error_listen_outputs_only_the_rounding_error():
    from ics_core.engine.runtime import Engine

    class Noise:
        channels = ["FL"]
        rng = np.random.default_rng(1)

        def read(self, n):
            return {"FL": self.rng.standard_normal(n) * 0.05}

    e = Engine(TWO_WAY, "p", block=512)
    e.set_source(Noise())
    e.set_arithmetic("q8.24")
    e.set_error_listen(0.0)
    for _ in range(20):                               # past the cross-fade
        _, y = e.render()
    assert 0 < np.max(np.abs(y)) < 1e-3               # small, but not zero: fixed point is not exact
    e.set_arithmetic("f64")
    for _ in range(20):
        _, y = e.render()
    assert np.max(np.abs(y)) < 1e-12
