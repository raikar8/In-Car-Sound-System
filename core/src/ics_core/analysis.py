"""Seat analysis: which speakers make up what each seat hears, band by band.

Inputs are the measured (or simulated) transfer functions from every output to the six
microphones around each head, and the speaker feeds: either predicted from the DSP graph
(static view, pink noise on chosen channels) or taken live from the running engine.

Per seat and 1/3-octave band [IEC61260]:
- total:        what the seat hears, power-averaged over its 6 microphones
- contribution: each output on its own (as if soloed)
- summation:    total minus the power sum of the contributions. 0 dB: the outputs add like
                uncorrelated sources; up to +3 dB per doubling: they add in phase;
                negative: they cancel at this seat (comb filtering, crossover phase errors).
                An engineer reads this as "where are my speakers fighting each other?"
- arrivals:     when each output's direct sound reaches the seat, including its DSP delay.
                The first arrivals within ~1 ms decide where the image sits (precedence
                effect [Litovsky1999]); the rest mostly add tone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .measure import MeasurementSet
from .sim import channel_to_outputs
from .vehicle import VehicleProfile

# Nominal 1/3-octave centre frequencies, 20 Hz - 20 kHz.
BANDS_HZ = np.array([20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000,
                     1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000], dtype=float)


def _db(p: np.ndarray) -> np.ndarray:
    return 10 * np.log10(np.maximum(p, 1e-20))


@dataclass
class SeatView:
    seat: str
    bands_hz: list[float]
    total_db: list[float]
    contributions_db: dict[str, list[float]]     # slot -> per band
    summation_db: list[float]
    target_db: list[float]
    arrivals: list[dict[str, Any]]               # sorted by arrival time
    deviation_rms_db: float

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class SeatAnalyzer:
    """Precomputes per-seat transfer matrices; then each analysis is a few array operations."""

    def __init__(self, vehicle: VehicleProfile, meas: MeasurementSet, target_db_fn=None) -> None:
        self.vehicle, self.meas = vehicle, meas
        self.freqs = meas.freqs
        self.slots = sorted(meas.H)
        edges = BANDS_HZ[:, None] * 2.0 ** (np.array([-1, 1]) / 6)
        self.band_of = np.full(len(self.freqs), -1)
        for b, (lo, hi) in enumerate(edges):
            self.band_of[(self.freqs >= lo) & (self.freqs < hi)] = b
        self.valid = self.band_of >= 0
        self.seat_mics = {s: meas.seat_mics(s) for s in vehicle.seats}
        # (mics, outputs, freqs) per seat
        self.H = {s: np.stack([meas.H[slot][idx] for slot in self.slots], axis=1).astype(complex)
                  for s, idx in self.seat_mics.items()}
        self.target_db_fn = target_db_fn

    def _band_mean(self, power: np.ndarray) -> np.ndarray:
        """power (..., F) -> (..., B) mean within each band."""
        out = np.zeros(power.shape[:-1] + (len(BANDS_HZ),))
        counts = np.bincount(self.band_of[self.valid], minlength=len(BANDS_HZ))
        for b in range(len(BANDS_HZ)):
            if counts[b]:
                out[..., b] = power[..., self.band_of == b].mean(axis=-1)
        return out

    def _view(self, seat: str, feeds: list[np.ndarray], delays_s: dict[str, float], per_hz: bool = False) -> SeatView:
        """feeds: one (outputs, F) complex array per mutually uncorrelated source.

        per_hz: feeds are spectra (power per Hz), so band power = density x bandwidth.
        Otherwise feeds are already "per band" (static pink-noise view: equal power per band).
        """
        H = self.H[seat]                                       # (M, O, F)
        total = np.zeros(len(self.freqs))
        contrib = np.zeros((len(self.slots), len(self.freqs)))
        for e in feeds:
            p = H * e[None]                                    # (M, O, F)
            total += np.mean(np.abs(p.sum(axis=1)) ** 2, axis=0)
            contrib += np.mean(np.abs(p) ** 2, axis=0)
        tb, cb = self._band_mean(total), self._band_mean(contrib)
        if per_hz:
            width = BANDS_HZ * (2 ** (1 / 6) - 2 ** (-1 / 6))
            tb, cb = tb * width, cb * width
        summation = _db(tb) - _db(cb.sum(axis=0))
        total_db = _db(tb)
        mid = (BANDS_HZ >= 300) & (BANDS_HZ <= 3000)
        if self.target_db_fn is not None:
            target = self.target_db_fn(BANDS_HZ)
            target = target - target[mid].mean() + total_db[mid].mean()
        else:
            target = np.full(len(BANDS_HZ), total_db[mid].mean())
        band = (BANDS_HZ >= 40) & (BANDS_HZ <= 12500) & (tb > 0)
        dev = (total_db - target)[band]
        idx = self.seat_mics[seat]
        arrivals = []
        hi = (BANDS_HZ >= 500) & (BANDS_HZ <= 4000)
        for k, slot in enumerate(self.slots):
            lvl = float(_db(cb[k][hi].mean())) if cb[k][hi].mean() > 0 else -200.0
            if lvl < -150:
                continue
            arrivals.append({"slot": slot, "ms": round(1000 * (float(np.median(self.meas.arrival_s[slot][idx]))
                                                                 + delays_s.get(slot, 0.0)), 3),
                             "levelDb": round(lvl, 1)})
        arrivals.sort(key=lambda a: a["ms"])
        if arrivals:
            t0 = arrivals[0]["ms"]
            loud = max(a["levelDb"] for a in arrivals)
            for a in arrivals:
                a["relMs"] = round(a["ms"] - t0, 3)
                a["precedence"] = a["relMs"] <= 1.0 and a["levelDb"] > loud - 10
        r = lambda arr: [round(float(v), 2) for v in arr]      # noqa: E731
        return SeatView(seat, BANDS_HZ.tolist(), r(total_db),
                        {slot: r(_db(cb[k])) for k, slot in enumerate(self.slots)},
                        r(summation), r(target), arrivals, round(float(np.sqrt(np.mean((dev - dev.mean()) ** 2))) if dev.size else 0.0, 2))

    def static(self, graph: dict[str, Any], preset: str, channels: tuple[str, ...] = ("FL", "FR"),
               correlated: bool = False) -> dict[str, SeatView]:
        """Pink noise (equal power per band; on a log grid that is a flat spectrum) on the channels."""
        feeds_per_ch = []
        for ch in channels:
            if ch not in graph["virtualChannels"]:
                continue
            outs = channel_to_outputs(graph, ch, self.freqs, preset)
            feeds_per_ch.append(np.stack([outs.get(f"o:{s}", np.zeros(len(self.freqs))) for s in self.slots]))
        if not feeds_per_ch:
            feeds_per_ch = [np.zeros((len(self.slots), len(self.freqs)), dtype=complex)]
        feeds = [sum(feeds_per_ch)] if correlated else feeds_per_ch
        delays = _preset_delays(graph, preset)
        return {s: self._view(s, feeds, delays) for s in self.vehicle.seats}

    def fine(self, graph: dict[str, Any], preset: str, channels: tuple[str, ...] = ("FL", "FR"),
             correlated: bool = False, smoothing_oct: float = 1 / 12, decimate: int = 2) -> dict[str, Any]:
        """High-resolution frequency response per seat (pink noise on the channels), like a
        measurement-software transfer-function plot: 6-mic power average, fractional-octave
        power smoothing, on a log grid (48 points/octave, decimated for display)."""
        from .eqfit import smooth_power

        feeds = []
        for ch in channels:
            if ch in graph["virtualChannels"]:
                outs = channel_to_outputs(graph, ch, self.freqs, preset)
                feeds.append(np.stack([outs.get(f"o:{s}", np.zeros(len(self.freqs))) for s in self.slots]))
        if correlated and feeds:
            feeds = [sum(feeds)]
        keep = (self.freqs >= 20) & (self.freqs <= 20000)
        sel = np.flatnonzero(keep)[::decimate]
        f = self.freqs[sel]
        mid = (f >= 300) & (f <= 3000)
        curves, levels = {}, {}
        for seat in self.vehicle.seats:
            H = self.H[seat]
            power = np.zeros(len(self.freqs))
            for e in feeds:
                power += np.mean(np.abs((H * e[None]).sum(axis=1)) ** 2, axis=0)
            c = _db(smooth_power(self.freqs, power, smoothing_oct))[sel]
            levels[seat] = float(c[mid].mean())
            curves[seat] = [round(float(v - levels[seat]), 2) for v in c]   # 0 dB = mean of 300 Hz-3 kHz
        ref = max(levels.values()) if levels else 0.0
        target = self.target_db_fn(f) if self.target_db_fn else np.zeros(len(f))
        target = target - target[mid].mean()
        return {"freqs": [round(float(x), 2) for x in f], "seats": curves,
                "levelDb": {k: round(v - ref, 2) for k, v in levels.items()},   # vs the loudest seat
                "target": [round(float(v), 2) for v in target], "smoothingOct": smoothing_oct}

    def live(self, graph: dict[str, Any], preset: str, taps: dict[str, np.ndarray], fs: int) -> dict[str, SeatView]:
        """Analyse the speaker feeds the engine actually produced (last tap_len samples)."""
        n = len(next(iter(taps.values()))) if taps else 8192
        win = np.hanning(n)
        bins = np.clip(np.round(self.freqs * n / fs).astype(int), 0, n // 2)
        feed = np.zeros((len(self.slots), len(self.freqs)), dtype=complex)
        scale = 2 / win.sum()
        for k, slot in enumerate(self.slots):
            x = taps.get(f"o:{slot}")
            if x is not None:
                feed[k] = np.fft.rfft(x * win)[bins] * scale
        # The delays are already inside the live signals; report them for the arrival list only.
        return {s: self._view(s, [feed], _preset_delays(graph, preset), per_hz=True) for s in self.vehicle.seats}


def _preset_delays(graph: dict[str, Any], preset: str) -> dict[str, float]:
    fs = graph["sampleRate"]
    return {o["slot"]: o["presets"][preset]["delaySamples"] / fs for o in graph["outputs"] if preset in o["presets"]}
