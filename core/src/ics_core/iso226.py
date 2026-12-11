"""Equal-loudness contours (ISO 226:2003) and volume-dependent loudness compensation.

Hearing is less sensitive to low (and very high) frequencies at low levels: turn music down
by 20 dB and the bass seems to drop by more than 20 dB [Fletcher1933], [ISO226]. A loudness
control adds back what the ear loses, so the tonal balance the tune was voiced at survives
at lower volumes.

ISO 226:2003 Eq. (1) gives the sound pressure level Lp of a pure tone at frequency f that
sounds as loud as a 1 kHz tone at L_N phon, from three parameters per 1/3-octave band
(Table 1): the loudness exponent alpha_f, the transfer-function magnitude L_U, and the
hearing threshold T_f. The equation is defined from 20 phon up to 90 phon (80 phon from
5 kHz up); outside that range this module holds the nearest defined level.

Compensation at volume v (dB, <= 0) for a tune voiced at ref_phon:

    comp(f) = [Lp(f, ref + v) - Lp(f, ref)] - v

The volume control already lowers every frequency by v; comp is the extra EQ that makes the
change in sound pressure level at f equal to the change the ear needs there. It is 0 dB at
1 kHz by construction and never more than -v (it can only undo, never exceed, the cut).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .dsp import Biquad, high_shelf, low_shelf, peaking, response

# ISO 226:2003 Table 1: frequency (Hz), alpha_f, L_U (dB), T_f (dB)
TABLE1 = np.array([
    (20, 0.532, -31.6, 78.5), (25, 0.506, -27.2, 68.7), (31.5, 0.480, -23.0, 59.5),
    (40, 0.455, -19.1, 51.1), (50, 0.432, -15.9, 44.0), (63, 0.409, -13.0, 37.5),
    (80, 0.387, -10.3, 31.5), (100, 0.367, -8.1, 26.5), (125, 0.349, -6.2, 22.1),
    (160, 0.330, -4.5, 17.9), (200, 0.315, -3.1, 14.4), (250, 0.301, -2.0, 11.4),
    (315, 0.288, -1.1, 8.6), (400, 0.276, -0.4, 6.2), (500, 0.267, 0.0, 4.4),
    (630, 0.259, 0.3, 3.0), (800, 0.253, 0.5, 2.2), (1000, 0.250, 0.0, 2.4),
    (1250, 0.246, -2.7, 3.5), (1600, 0.244, -4.1, 1.7), (2000, 0.243, -1.0, -1.3),
    (2500, 0.243, 1.7, -4.2), (3150, 0.243, 2.5, -6.0), (4000, 0.242, 1.2, -5.4),
    (5000, 0.242, -2.1, -1.5), (6300, 0.245, -7.1, 6.0), (8000, 0.254, -11.2, 12.6),
    (10000, 0.271, -10.7, 13.9), (12500, 0.301, -3.1, 12.3),
])
FREQS = TABLE1[:, 0]
MIN_PHON = 20.0


def max_phon(f: np.ndarray | float) -> np.ndarray:
    """Upper limit of Eq. (1): 90 phon to 4 kHz, 80 phon from 5 kHz."""
    return np.where(np.asarray(f) <= 4000, 90.0, 80.0)


def spl_at_table(phon: float) -> np.ndarray:
    """Eq. (1): Lp (dB SPL) at the 29 table frequencies for a loudness level in phon (clamped to the valid range)."""
    af, lu, tf = TABLE1[:, 1], TABLE1[:, 2], TABLE1[:, 3]
    ln = np.clip(phon, MIN_PHON, max_phon(FREQS))
    a = 4.47e-3 * (10 ** (0.025 * ln) - 1.15) + (0.4 * 10 ** ((tf + lu) / 10 - 9)) ** af
    return 10 / af * np.log10(a) - lu + 94


def spl(phon: float, freqs: np.ndarray) -> np.ndarray:
    """Equal-loudness contour at arbitrary frequencies (interpolated in log frequency, held outside 20-12.5k)."""
    return np.interp(np.log10(np.clip(freqs, FREQS[0], FREQS[-1])), np.log10(FREQS), spl_at_table(phon))


def compensation_db(freqs: np.ndarray, volume_db: float, ref_phon: float = 80.0) -> np.ndarray:
    """Extra EQ (dB) that keeps the tonal balance of ref_phon at volume volume_db (<= 0)."""
    v = min(float(volume_db), 0.0)
    comp = spl(ref_phon + v, freqs) - spl(ref_phon, freqs) - v
    return np.clip(comp, 0.0 if v == 0 else -60.0, -v)


# ---- realisation as a short biquad cascade (what a car DSP would run) -------------------------------

_FIT_F = np.geomspace(20, 16000, 160)


@dataclass(frozen=True)
class LoudnessEq:
    volume_db: float
    ref_phon: float
    sections: tuple[Biquad, ...]
    max_error_db: float          # worst |fit - ISO 226 target| over 25 Hz - 12.5 kHz

    def sos(self) -> np.ndarray:
        if not self.sections:
            return np.array([[1.0, 0, 0, 1.0, 0, 0]])
        return np.array([[b.b0, b.b1, b.b2, 1.0, b.a1, b.a2] for b in self.sections])


def _cascade(p: np.ndarray, fs: int) -> list[Biquad]:
    lf_g, lf_f, b_g, b_f, b_q, m_g, m_f, m_q, h_g, h_f, h_q, hs_g = p
    return [low_shelf(lf_f, lf_g, fs), peaking(b_f, b_q, b_g, fs), peaking(m_f, m_q, m_g, fs),
            peaking(h_f, h_q, h_g, fs), high_shelf(11000, hs_g, fs)]


def design(volume_db: float, ref_phon: float = 80.0, fs: int = 48000) -> LoudnessEq:
    """Fit a low shelf, three peaks and a high shelf to the ISO 226 compensation curve (least squares in dB)."""
    from scipy.optimize import least_squares

    target = compensation_db(_FIT_F, volume_db, ref_phon)
    band = (_FIT_F >= 25) & (_FIT_F <= 12500)
    if np.max(np.abs(target)) < 0.05:
        return LoudnessEq(volume_db, ref_phon, (), 0.0)

    def resid(p: np.ndarray) -> np.ndarray:
        h = response(_cascade(p, fs), _FIT_F, fs)
        return (20 * np.log10(np.abs(h)) - target)[band]

    k = -min(volume_db, 0.0) / 20                                   # shapes scale ~ with the cut
    p0 = np.array([10 * k, 150, 0, 60, 1, -0.7 * k, 2800, 1, 1.5 * k, 12000, 1.5, 0])
    lo = np.array([-30, 40, -15, 25, 0.3, -12, 800, 0.3, -12, 5000, 0.3, -12])
    hi = np.array([40, 1000, 15, 400, 4, 12, 6000, 4, 15, 16000, 4, 12])
    fit = least_squares(resid, np.clip(p0, lo + 1e-6, hi - 1e-6), bounds=(lo, hi), x_scale="jac")
    secs = tuple(_cascade(fit.x, fs))
    err = float(np.max(np.abs(resid(fit.x))))
    return LoudnessEq(volume_db, ref_phon, secs, err)


def equivalent_phon(volume_db: float, ref_phon: float = 80.0) -> float:
    return max(MIN_PHON, ref_phon + min(volume_db, 0.0))


def _check() -> None:                                          # pragma: no cover - quick self-check
    # 1 kHz on any contour equals its phon value (by definition of the phon)
    for p in (20, 40, 60, 80):
        assert abs(spl_at_table(p)[17] - p) < 0.1, p
    assert math.isclose(float(compensation_db(np.array([1000.0]), -20)[0]), 0.0, abs_tol=0.1)
