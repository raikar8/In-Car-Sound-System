"""Cabin model, measurement chain, EQ fitter and calibration solver."""

from __future__ import annotations

import io
import re
from dataclasses import replace

import numpy as np
import pytest

from conftest import EXAMPLES, REPO
from ics_core.cabin import CabinModel
from ics_core.calibrate import CalibrationConfig, calibrate
from ics_core.cli import main
from ics_core.eqfit import FitLimits, Peq, fit_peq, peq_db, smooth_power
from ics_core.graph import build_graph
from ics_core.install import load_install
from ics_core.measure import FS, deconvolve, ess_sweep, log_grid, simulate_measurements
from ics_core.sim import channel_to_outputs
from ics_core.topology import solve_topology
from ics_core.vehicle import load_vehicle


@pytest.fixture(scope="module")
def vehicle():
    return load_vehicle(EXAMPLES / "vehicles" / "generic-sedan.yaml")


@pytest.fixture(scope="module")
def basic():
    inst = load_install(EXAMPLES / "installs" / "sedan-basic.yaml")
    topo = solve_topology(inst.registry, inst.vehicle)
    return inst, topo


@pytest.fixture(scope="module")
def basic_reversed(basic):
    inst, topo = basic
    meas = simulate_measurements(inst.vehicle, inst.registry.installed(), reverse_polarity=("FR_PILLAR",))
    return meas, calibrate(topo, inst.vehicle, meas)


@pytest.fixture(scope="module")
def full():
    inst = load_install(EXAMPLES / "installs" / "sedan-full.yaml")
    topo = solve_topology(inst.registry, inst.vehicle)
    meas = simulate_measurements(inst.vehicle, inst.registry.installed())
    return inst, topo, meas, calibrate(topo, inst.vehicle, meas)


# ---- measurement primitives ----------------------------------------------------------------

def test_sweep_deconvolution_recovers_impulse():
    sweep = ess_sweep(15, 22000, 0.5)
    delay, gain = 480, 0.3
    recording = np.zeros(len(sweep) + 4096)
    recording[delay:delay + len(sweep)] = gain * sweep
    h = deconvolve(recording, sweep, 2048, 15, 22000)
    assert int(np.argmax(np.abs(h))) == delay
    spectrum = np.abs(np.fft.rfft(h))
    f = np.fft.rfftfreq(len(h), 1 / FS)
    band = (f >= 100) & (f <= 15000)          # 2048-sample window: ~23 Hz resolution
    assert np.allclose(spectrum[band], gain, rtol=0.05)


def test_smoothing_keeps_flat_and_conserves_power():
    f = log_grid()
    assert np.allclose(smooth_power(f, np.ones_like(f)), 1.0)
    spiky = np.ones_like(f)
    spiky[400] = 100.0
    sm = smooth_power(f, spiky, 1 / 3)
    assert sm.max() < 10 and sm[400] > 1.5


# ---- cabin model -----------------------------------------------------------------------------

def test_cabin_summary_plausible(vehicle):
    s = CabinModel(vehicle).summary()
    assert 3 < s.volume_m3 < 7
    assert 0.1 < s.t60_s[0] < 0.5 and s.t60_s[-1] < 0.1          # damped, shorter at high frequency
    assert all(a < b for a, b in zip(s.t60_s[1:], s.t60_s[:-1]))  # decreasing with frequency
    assert 40 < s.first_modes[0][0] < 90                          # first length mode of a ~2.9 m cabin


def test_materials_change_reverberation(vehicle):
    cloth = CabinModel(vehicle, occupants=[]).t60_bands
    leather = CabinModel(replace(vehicle, cabin={**vehicle.cabin, "seatMaterial": "leather"}), occupants=[]).t60_bands
    full_car = CabinModel(vehicle, occupants=list(vehicle.seats)).t60_bands
    assert np.all(leather[2:] > cloth[2:])        # leather absorbs less above 500 Hz -> livelier
    assert np.all(full_car < cloth)               # passengers absorb sound
    glass_roof = replace(vehicle, cabin={**vehicle.cabin, "surfaces": {**vehicle.cabin["surfaces"],
                                                                         "ceiling": "panoramic-glass-roof"}})
    assert np.all(CabinModel(glass_roof).t60_bands[2:] > CabinModel(vehicle).t60_bands[2:])


def test_modal_and_geometric_models_agree_in_crossfade_band(vehicle):
    cab = CabinModel(vehicle)
    band = (cab.freqs >= 150) & (cab.freqs <= 240)
    diffs = []
    for slot, seat in (("FL_DOOR_LOW", "driver"), ("FR_DOOR_LOW", "passenger"), ("RL_DOOR", "rearLeft"),
                       ("CENTER_DASH", "driver")):
        src, rcv = np.asarray(vehicle.slots[slot].pos), np.asarray(vehicle.seats[seat].ear)
        ratio = np.mean(np.abs(cab._modal(src, rcv)[band]) ** 2) / np.mean(np.abs(cab._geometric(src, rcv)[band]) ** 2)
        diffs.append(10 * np.log10(ratio))
    assert abs(np.mean(diffs)) < 1.5 and max(map(abs, diffs)) < 3.0


def test_cabin_gain_at_low_frequencies(vehicle):
    cab = CabinModel(vehicle)
    h = cab.transfer(vehicle.slots["FL_DOOR_LOW"].pos, vehicle.seats["driver"].ear)
    f = cab.freqs

    def level(lo, hi):
        return 10 * np.log10(np.mean(np.abs(h[(f >= lo) & (f <= hi)]) ** 2))

    # Sealed-cabin pressure gain below the first length mode (~60 Hz). Between 30 and 40 Hz
    # there is a real dip: the zero mode and the first length mode cancel when the source and
    # the listener sit at opposite ends of the cabin.
    assert level(16, 25) - level(300, 2000) > 10


# ---- measurement chain -------------------------------------------------------------------------

def test_measurement_arrivals_and_polarity(basic_reversed):
    meas, _ = basic_reversed
    assert meas.H["FL_PILLAR"].shape == (len(meas.mics), len(meas.freqs))
    assert np.all(meas.polarity["FR_PILLAR"] == -1)
    assert np.all(meas.polarity["FL_PILLAR"] == 1)
    assert np.median(meas.snr_db["FL_PILLAR"]) > 40


def test_measurement_is_deterministic(basic):
    inst, _ = basic
    a = simulate_measurements(inst.vehicle, inst.registry.installed(), seed=3)
    b = simulate_measurements(inst.vehicle, inst.registry.installed(), seed=3)
    assert np.array_equal(a.H["RL_DOOR"], b.H["RL_DOOR"])


# ---- EQ fitter ------------------------------------------------------------------------------------

def test_fit_removes_a_peak():
    f = log_grid()
    true = Peq(250.0, 4.0, 8.0)
    error = peq_db([true], f, FS)
    filters = fit_peq(f, error, (60, 2000), FS)
    residual = error + peq_db(filters, f, FS)
    m = (f >= 60) & (f <= 2000)
    assert np.ptp(residual[m]) < 2.0
    assert all(p.gain_db < 0 for p in filters if p.kind == "peak")


def test_fit_does_not_fill_narrow_or_inconsistent_dips():
    f = log_grid()
    narrow = peq_db([Peq(1000.0, 12.0, -12.0)], f, FS)
    assert not any(p.gain_db > 0 for p in fit_peq(f, narrow, (200, 8000), FS))
    broad = peq_db([Peq(1000.0, 0.9, -6.0)], f, FS)
    noisy = np.full_like(f, 6.0)                     # dip not consistent across mic positions
    assert not any(p.gain_db > 0 for p in fit_peq(f, broad, (200, 8000), FS, spatial_std_db=noisy))
    boosts = fit_peq(f, broad, (200, 8000), FS)
    assert any(p.gain_db > 0 for p in boosts)        # a broad, consistent dip may be boosted ...
    assert peq_db(boosts, f, FS).max() <= FitLimits().max_boost_db + 1e-6   # ... but only so far


# ---- calibration ----------------------------------------------------------------------------------

def test_reversed_module_is_compensated(basic_reversed):
    _, res = basic_reversed
    assert res.ok
    status = {c.slot: c.status for c in res.checks}
    assert status["FR_PILLAR"] == "reversed"
    assert res.tune.polarity["FR_PILLAR"] == -1
    assert any(i.code == "reversed-polarity" for i in res.issues)


def test_swapped_modules_block_calibration(basic):
    inst, topo = basic
    meas = simulate_measurements(inst.vehicle, inst.registry.installed(),
                                 swaps={"FL_PILLAR": "FR_PILLAR", "FR_PILLAR": "FL_PILLAR"})
    res = calibrate(topo, inst.vehicle, meas)
    assert not res.ok and res.tune is None
    wrong = {c.slot: c.best_slot for c in res.checks if c.status == "wrong-slot"}
    assert wrong == {"FL_PILLAR": "FR_PILLAR", "FR_PILLAR": "FL_PILLAR"}


def test_calibration_improves_every_seat(full):
    _, _, _, res = full
    assert res.ok
    for key, m in res.metrics.items():
        assert m["after"] < m["before"], key
    assert np.mean([m["after"] for m in res.metrics.values()]) < 3.0


def test_calibration_respects_boost_limit(full):
    _, _, meas, res = full
    limit = CalibrationConfig().limits.max_boost_db
    for filters in list(res.tune.eq.values()) + [f for p in res.tune.preset_eq.values() for f in p.values()]:
        assert peq_db(filters, meas.freqs, meas.fs).max() <= limit + 1e-6


def test_calibration_gains_only_attenuate_and_delays_non_negative(full):
    _, _, _, res = full
    for per_out in res.tune.presets.values():
        assert min(o.delay_samples for o in per_out.values()) == 0
        assert max(o.gain_db for o in per_out.values()) <= 1e-9


def test_graph_carries_eq_and_polarity(basic, basic_reversed):
    _, topo = basic
    _, res = basic_reversed
    graph = build_graph(topo, res.tune)
    outs = {o["id"]: o for o in graph["outputs"]}
    assert outs["o:FR_PILLAR"]["polarity"] == -1
    eq_slot = next(s for s, e in res.tune.eq.items() if e)
    assert outs[f"o:{eq_slot}"]["eq"]
    # The simulator applies the EQ: the output response changes when EQ is removed.
    f = log_grid(100, 10000, 12)
    with_eq = channel_to_outputs(graph, "FL", f, "front")
    flat_graph = build_graph(topo, replace(res.tune, eq={}))
    without = channel_to_outputs(flat_graph, "FL", f, "front")
    assert any(not np.allclose(with_eq[k], without[k]) for k in with_eq)


def test_cli_calibrate(tmp_path):
    out = io.StringIO()
    import contextlib

    with contextlib.redirect_stdout(out):
        rc = main(["calibrate", str(EXAMPLES / "installs" / "sedan-basic.yaml"),
                   "--reverse", "FR_PILLAR", "--graph", str(tmp_path / "g.json")])
    text = out.getvalue()
    assert rc == 0
    assert "reversed" in text and "Verification" in text and "T60 ms" in text
    assert (tmp_path / "g.json").exists()

    with contextlib.redirect_stdout(io.StringIO()):
        rc = main(["calibrate", str(EXAMPLES / "installs" / "sedan-basic.yaml"),
                   "--swap", "FL_PILLAR=FR_PILLAR", "--swap", "FR_PILLAR=FL_PILLAR"])
    assert rc == 2


# ---- citations ------------------------------------------------------------------------------------

def test_every_cited_key_is_in_references():
    refs = (REPO / "docs" / "references.md").read_text(encoding="utf-8")
    defined = set(re.findall(r"\*\*\[([^\]]+)\]\*\*", refs)) | {"Logic7", "QuantumLogic"}
    src = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "core" / "src" / "ics_core").glob("*.py"))
    docstrings = "\n".join(re.findall(r'"""(.*?)"""', src, flags=re.S))
    cited = set(re.findall(r"\[([A-Z][A-Za-z'\-]*\d{4}|[A-Z][A-Za-z0-9\-]+-[A-Za-z0-9\-]+|RBJ|MSO)\]", docstrings))
    missing = cited - defined
    assert not missing, f"cited in code but not in docs/references.md: {sorted(missing)}"
    assert len(cited) > 15
