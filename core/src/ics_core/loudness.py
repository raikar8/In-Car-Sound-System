"""Loudness at the listener's ears, for fair (level-matched) comparisons between tunes.

A louder version of the same sound is preferred in listening tests even when nothing else
differs, so tunes must be compared at equal loudness [Toole2018]. The level used here:

- the test signal is pink noise on the source channels (the standard matching signal);
- each speaker's feed is taken through the tune's graph (including its headroom pre-gain) and
  the binaural cabin response to both ears of the chosen seat;
- the ear spectra are K-weighted (ITU-R BS.1770: a high-frequency shelf for the head and a
  high-pass for low-frequency insensitivity) and the power of both ears is summed [ITU-R-BS1770].

The result is a relative loudness in dB (LK). Tunes are matched by turning the louder ones down
to the quietest, so matching never adds gain and never costs headroom.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.signal import freqz

# ITU-R BS.1770-4, coefficients at 48 kHz: stage 1 (head shelf) and stage 2 (RLB high-pass).
_K1 = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
_K2 = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def k_weighting_power(freqs: np.ndarray, fs: int = 48000) -> np.ndarray:
    """|K(f)|^2 of the BS.1770 K-weighting filter (defined at 48 kHz)."""
    if fs != 48000:
        raise ValueError("K-weighting coefficients here are for 48 kHz")
    w = 2 * np.pi * np.asarray(freqs, dtype=float) / fs
    _, h1 = freqz(*_K1, worN=w)
    _, h2 = freqz(*_K2, worN=w)
    return np.abs(h1 * h2) ** 2


def ear_spectra(irs_seat: dict[str, np.ndarray], n: int | None = None) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """rfft of every speaker's binaural response at one seat: (freqs, {slot: (2, F)})."""
    n = n or next(iter(irs_seat.values())).shape[-1]
    f = np.fft.rfftfreq(n, 1 / 48000)
    return f, {slot: np.fft.rfft(ir, n) for slot, ir in irs_seat.items()}


def seat_loudness(graph: dict[str, Any], preset: str | None, freqs: np.ndarray, ears: dict[str, np.ndarray],
                  channels: tuple[str, ...] = ("FL", "FR"), correlated: bool = False,
                  input_gain_db: float = 0.0) -> float:
    """K-weighted loudness (dB, relative) of pink noise on `channels`, at both ears of a seat."""
    from .sim import channel_to_outputs

    band = (freqs >= 20) & (freqs <= 20000)
    f = freqs[band]
    weight = k_weighting_power(f) / f                       # pink noise: power density ~ 1/f
    per_channel = []
    for ch in channels:
        acc = np.zeros((2, len(f)), dtype=complex)
        for oid, h in channel_to_outputs(graph, ch, f, preset).items():
            e = ears.get(oid[2:])
            if e is not None:
                acc += h[None, :] * e[:, band]
        per_channel.append(acc)
    if not per_channel:
        return -200.0
    if correlated:
        power = np.abs(sum(per_channel)) ** 2
    else:
        power = sum(np.abs(a) ** 2 for a in per_channel)
    total = float(np.sum(power.sum(axis=0) * weight))
    return 10 * np.log10(total + 1e-30) + input_gain_db


def match_offsets(levels: dict[str, float]) -> dict[str, float]:
    """Gain per tune (dB, <= 0) that brings every tune down to the quietest one."""
    if not levels:
        return {}
    ref = min(levels.values())
    return {t: round(ref - v, 2) for t, v in levels.items()}
