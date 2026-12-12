"""Road-noise cancellation: the adaptive controller on a toy plant with a known answer, the limits
on the real cabin, and the cancelled noise the app plays."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ics_core import anc as A
from ics_core.roadnoise import BANDS, RoadNoise

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _toy(primary=20, secondary=5):
    """One reference, one speaker, one microphone: the noise arrives `primary` samples after the
    reference, the anti-noise `secondary` samples after it is played."""
    f = np.fft.rfftfreq(A.N_GRID, 1 / A.FS_ANC)
    z = lambda d: np.exp(-2j * np.pi * f * d / A.FS_ANC)  # noqa: E731
    P = (0.5 * z(primary))[:, None, None]
    S = z(secondary)[:, None, None]
    return A.Rig(f, ["driver"], ["spk"], np.ones((len(f), 1, 1), complex), P, P.copy(), S, S.copy(), S.copy(),
                 1e-8, np.full(len(f), 1e-10), [("driver", 0)])


def test_fxlms_learns_the_delay_difference_and_cancels_in_band():
    rig = _toy()
    sim = A.simulate(rig, seconds=6, equalize=False)
    assert not sim["diverged"]
    w = sim["W"][0, 0]
    assert int(np.argmax(np.abs(w))) == 15                       # 20 - 5 samples
    red = A.band_reduction(sim["f"], *sim["errRoad"])[0]
    assert np.all(red[(BANDS >= 100) & (BANDS <= 315)] > 15)     # broadband, causal: cancels deeply
    assert np.all(red[(BANDS >= 40) & (BANDS < 100)] > 8)        # lower: 128 taps resolve it slowly


def test_without_a_time_advantage_broadband_noise_cannot_be_cancelled():
    late = A.simulate(_toy(primary=5, secondary=20), seconds=6, equalize=False)
    red = A.band_reduction(late["f"], *late["errRoad"])[0]
    assert np.all(red[(BANDS >= 40) & (BANDS <= 315)] < 1)


def test_the_90_degree_rule():
    rig = _toy()
    assert A.stability(rig) == pytest.approx(1.0)
    assert A.stability(rig, A.rotate(rig.S_model, 80)) > 0 > A.stability(rig, A.rotate(rig.S_model, 100))
    assert A.simulate(rig, seconds=6, model=A.rotate(rig.S_model, 60), equalize=False)["diverged"] is False
    bad = A.simulate(rig, seconds=6, model=A.rotate(rig.S_model, 150), equalize=False)
    assert bad["diverged"] or max(bad["curveDb"]) > 10


def test_min_phase_keeps_the_magnitude_and_is_causal():
    f = np.fft.rfftfreq(A.N_GRID, 1 / A.FS_ANC)
    mag = 1 / np.sqrt(1 + (f / 100) ** 4)
    H = A._min_phase(mag)
    assert np.allclose(np.abs(H), mag, rtol=1e-3)
    h = np.fft.irfft(H, A.N_GRID)
    assert np.sum(h[A.N_GRID // 2:] ** 2) < 1e-6 * np.sum(h ** 2)  # nothing before t = 0 (wrapped to the end)


def test_road_noise_cancellation_reduces_only_the_structure_borne_part():
    n = RoadNoise(seconds_pow2=15)
    n.set(speed_kmh=100, enabled=True)
    for _ in range(40):
        n.read(1024)                                              # glide to the target level
    red = np.zeros((2, len(BANDS)))
    red[:, (BANDS >= 50) & (BANDS <= 160)] = 6.0
    before = np.concatenate([n.read(4096) for _ in range(8)], axis=1)
    n.set_anc(red)
    after = np.concatenate([n.read(4096) for _ in range(8)], axis=1)

    def band(x, lo, hi):
        f = np.fft.rfftfreq(x.shape[1], 1 / 48000)
        p = np.abs(np.fft.rfft(x[0])) ** 2
        return 10 * np.log10(np.sum(p[(f >= lo) & (f < hi)]))

    assert band(before, 63, 125) - band(after, 63, 125) > 4        # the rumble drops
    assert abs(band(before, 1500, 3000) - band(after, 1500, 3000)) < 0.5   # tyre and wind noise stay
    n.set_anc(None)
    assert n._anc is None


@pytest.mark.slow
def test_real_cabin_limits_are_ordered_and_the_controller_works():
    from ics_core.hub import Hub

    hub = Hub(EXAMPLES / "installs" / "sedan-full.yaml", seed=0, cache_dir=EXAMPLES.parent / "out" / "cache",
              render_irs=False)
    rig = A.build(hub)
    assert rig.speakers and all(hub.modules[s].f_min_hz <= A.LF_SPEAKER_HZ for s in rig.speakers)
    assert rig.lead_ms["marginMs"] > 0                            # the accelerometers are ahead
    sim = A.simulate(rig, seconds=20)
    rep = A.report(rig, sim)
    d = rep["seats"]["driver"]
    assert d["wienerMicDb"] > d["micDb"] > 2
    assert min(d["earsDb"]) > 1.5
    curves = A.ear_curves(rep, "driver")
    assert curves.shape == (2, len(BANDS)) and np.all(curves[:, BANDS > 500] == 0)
