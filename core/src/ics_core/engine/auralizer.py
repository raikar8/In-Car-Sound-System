"""Headphone renderer: the engine's speaker feeds through binaural impulse responses of one seat.

Uniformly partitioned overlap-save convolution [Wefers2015]: each output's binaural IR
(2 x L) is split into P blocks of N samples; every block costs one FFT per output, P complex
multiply-adds per output and ear, and one inverse FFT per ear. Algorithmic latency is zero
beyond the audio block itself.

Seat changes and IR updates (a module added or removed) cross-fade between the old and new
convolution, like graph swaps in the engine. Solo and mute of individual outputs ramp over
one block. A final limiter protects the listener's ears: headphones are close to the ear,
so the default level is conservative and the ceiling is hard.
"""

from __future__ import annotations

import threading

import numpy as np

from .cascade import SwitchableCascade
from .runtime import soft_limit


class _Convolver:
    def __init__(self, irs: dict[str, np.ndarray], block: int) -> None:
        self.ids = sorted(irs)
        self.index = {oid: i for i, oid in enumerate(self.ids)}
        n = block
        length = max(ir.shape[1] for ir in irs.values()) if irs else n
        self.p = max(1, int(np.ceil(length / n)))
        self.n = n
        h = np.zeros((self.p, len(self.ids), 2, n + 1), dtype=np.complex64)
        for oid, ir in irs.items():
            padded = np.zeros((2, self.p * n), dtype=np.float32)
            padded[:, : ir.shape[1]] = ir
            for p in range(self.p):
                h[p, self.index[oid]] = np.fft.rfft(padded[:, p * n:(p + 1) * n], 2 * n)
        # Stored as (ear, partition, output, bin): each ring-buffer half is one contraction.
        self.h = np.ascontiguousarray(h.transpose(2, 0, 1, 3))
        self.fdl = np.zeros((self.p, len(self.ids), n + 1), dtype=np.complex64)
        self.prev = np.zeros((len(self.ids), n), dtype=np.float32)
        self.head = 0

    def __call__(self, x: np.ndarray) -> np.ndarray:
        """x: (n_ids, n) in self.ids order. Returns (2, n)."""
        frame = np.concatenate([self.prev, x], axis=1)
        self.prev = x.astype(np.float32)
        self.head = (self.head - 1) % self.p
        self.fdl[self.head] = np.fft.rfft(frame, axis=1)
        # The newest block sits at `head`; ring slot head+j holds the block delayed by j partitions.
        # Two contractions over the ring's halves avoid copying it into order every block.
        k = self.p - self.head
        y = np.einsum("pkb,epkb->eb", self.fdl[self.head:], self.h[:, :k])
        if self.head:
            y += np.einsum("pkb,epkb->eb", self.fdl[:self.head], self.h[:, k:])
        return np.fft.irfft(y, 2 * self.n, axis=1)[:, self.n:]


class BinauralRenderer:
    """Thread-safe: set_seat()/set_solo() from any thread, process() from the audio thread."""

    def __init__(self, seat_irs: dict[str, dict[str, np.ndarray]], seat: str, *, block: int = 512,
                 crossfade_blocks: int = 6, limit_dbfs: float = -1.0) -> None:
        self.block = block
        self._lock = threading.Lock()
        self._seat_irs = seat_irs
        self.seat = seat
        self._conv = _Convolver(seat_irs[seat], block)
        self._old: _Convolver | None = None
        self._fade = 0
        self._fade_blocks = crossfade_blocks
        self._gains: dict[str, float] = {}
        self._applied: dict[str, float] = {}
        self._limit = 10 ** (limit_dbfs / 20)
        self.clips = 0
        self.ear_peak_dbfs = [-120.0, -120.0]
        self.noise = None                        # optional driving noise at the ears: .active, .read(n) -> (2, n)
        self.headphone_eq = SwitchableCascade()  # correction for the listener's headphones (last stage)

    @property
    def seats(self) -> list[str]:
        return sorted(self._seat_irs)

    def set_seat(self, seat: str) -> None:
        self.update(self._seat_irs, seat)

    def update(self, seat_irs: dict[str, dict[str, np.ndarray]], seat: str | None = None) -> None:
        seat = seat or self.seat
        if seat not in seat_irs:
            raise KeyError(f"no impulse responses for seat {seat!r}")
        conv = _Convolver(seat_irs[seat], self.block)              # built outside the lock
        with self._lock:
            self._seat_irs, self.seat = seat_irs, seat
            self._old, self._conv, self._fade = self._conv, conv, 0

    def set_gains(self, gains: dict[str, float]) -> None:
        """Linear gain per output id (solo/mute); outputs not listed play at 1."""
        with self._lock:
            self._gains = dict(gains)

    def _feed(self, conv: _Convolver, ids: list[str], y: np.ndarray, gains: dict[str, float]) -> np.ndarray:
        x = np.zeros((len(conv.ids), y.shape[1]), dtype=np.float32)
        n = y.shape[1]
        for k, oid in enumerate(ids):
            slot = oid[2:] if oid.startswith("o:") else oid
            i = conv.index.get(slot)
            if i is None:
                continue
            g_new = gains.get(oid, 1.0)
            g_old = self._applied.get(oid, 1.0)
            ramp = g_new if g_old == g_new else np.linspace(g_old, g_new, n, endpoint=False)
            x[i] = y[k] * ramp
        return conv(x)

    def process(self, ids: list[str], y: np.ndarray) -> np.ndarray:
        """Speaker feeds (len(ids), n) -> ears (2, n)."""
        with self._lock:
            conv, old, fade, gains = self._conv, self._old, self._fade, self._gains
        ears = self._feed(conv, ids, y, gains)
        if old is not None:
            n = y.shape[1]
            pos = (fade * n + np.arange(n)) / (self._fade_blocks * n)
            w = np.sin(0.5 * np.pi * np.clip(pos, 0, 1))
            ears = w * ears + np.cos(0.5 * np.pi * np.clip(pos, 0, 1)) * self._feed(old, ids, y, gains)
            with self._lock:
                self._fade += 1
                if self._fade >= self._fade_blocks:
                    self._old = None
        self._applied = {oid: gains.get(oid, 1.0) for oid in ids}
        noise = self.noise
        if noise is not None and noise.active:
            ears = ears + noise.read(ears.shape[1])
        if not self.headphone_eq.idle:
            ears = self.headphone_eq.process(np.asarray(ears, dtype=np.float64))
        ears, over = soft_limit(ears, self._limit)
        self.clips += int(over.any())
        for e in range(2):
            peak = float(np.max(np.abs(ears[e]))) if ears.shape[1] else 0.0
            self.ear_peak_dbfs[e] = max(20 * np.log10(peak + 1e-9), self.ear_peak_dbfs[e] - 0.3)
        return ears
