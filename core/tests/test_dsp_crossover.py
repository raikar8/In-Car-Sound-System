import numpy as np
import pytest

from ics_core.crossover import Tier, plan_crossover
from ics_core.dsp import butterworth_qs, linkwitz_riley, lr_allpass, response
from ics_core.registry import InstalledModule

from conftest import make_descriptor

FS = 48000
FREQS = np.geomspace(10, 22000, 800)


def tier(kind, f_min, f_max, hp_min, lp_max=None):
    d = make_descriptor(kind, f_min, f_max, hp_min, lp_max)
    return Tier(kind, (InstalledModule(f"S_{kind.upper()}", d),))


def test_butterworth_qs():
    assert butterworth_qs(2) == pytest.approx([0.7071068])
    assert butterworth_qs(4) == pytest.approx([0.5411961, 1.3065630])


@pytest.mark.parametrize("order", [4, 8])
@pytest.mark.parametrize("fc", [80.0, 950.0, 3800.0])
def test_lr_lowpass_plus_highpass_equals_allpass(order, fc):
    lp = response(linkwitz_riley("lp", fc, order, FS), FREQS, FS)
    hp = response(linkwitz_riley("hp", fc, order, FS), FREQS, FS)
    ap = response(lr_allpass(fc, order, FS), FREQS, FS)
    assert np.allclose(np.abs(lp + hp), 1.0, atol=1e-9)
    assert np.allclose(lp + hp, ap, atol=1e-9)


@pytest.mark.parametrize("order", [4, 8])
def test_lr_is_minus_6db_at_fc(order):
    lp = response(linkwitz_riley("lp", 1000.0, order, FS), np.array([1000.0]), FS)
    assert 20 * np.log10(abs(lp[0])) == pytest.approx(-6.02, abs=0.01)


def test_wide_overlap_gives_lr4_ok():
    xo = plan_crossover(tier("woofer", 45, 5000, 40), tier("tweeter", 1500, 20000, 1600))
    assert (xo.status, xo.order) == ("ok", 4)
    assert xo.fc_hz == pytest.approx(2828.4, abs=0.1)  # sqrt(1600*sqrt2 * 5000/sqrt2)


def test_narrow_overlap_gives_lr8():
    xo = plan_crossover(tier("woofer", 45, 3000, 40), tier("tweeter", 2500, 20000, 2400))
    assert (xo.status, xo.order) == ("narrow", 8)
    assert 2500 <= xo.fc_hz <= 3000


def test_gap_is_flagged_and_never_below_hp_min():
    xo = plan_crossover(tier("woofer", 45, 1500, 40), tier("tweeter", 3000, 20000, 2800))
    assert xo.status == "gap"
    assert xo.fc_hz >= 2800


def test_parallel_modules_use_the_tightest_band():
    a = make_descriptor("woofer", 40, 4000, 35)
    b = make_descriptor("woofer", 60, 3000, 50)
    t = Tier("woofer", (InstalledModule("A", a), InstalledModule("B", b)))
    assert (t.f_min_hz, t.f_max_hz, t.hp_min_hz) == (60, 3000, 50)
