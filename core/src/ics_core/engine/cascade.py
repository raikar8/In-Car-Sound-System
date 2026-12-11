"""A biquad cascade whose coefficients can change while audio runs, without clicks.

Used for the stages that change with a control rather than with a tune: loudness compensation
(follows the volume) and headphone correction (follows the chosen headphone). set() may be
called from any thread; process() runs on the audio thread. On a change the old and new
filters both run for one block and are cross-faded (equal power); the new filter starts from
the old one's state when the section count matches, so its start-up transient is small.
"""

from __future__ import annotations

import threading

import numpy as np

from .fastfilt import sosfilt_rows

_IDENTITY = np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]])


class SwitchableCascade:
    def __init__(self, sos: np.ndarray | None = None, gain: float = 1.0) -> None:
        self._lock = threading.Lock()
        self._sos = np.ascontiguousarray(_IDENTITY if sos is None else sos, dtype=np.float64)
        self._gain = float(gain)
        self._pending: tuple[np.ndarray, float] | None = None
        self._zi: np.ndarray | None = None
        self.bypass = sos is None and gain == 1.0

    @property
    def sos(self) -> np.ndarray:
        return self._sos

    @property
    def has_pending(self) -> bool:
        return self._pending is not None

    @property
    def idle(self) -> bool:
        """Nothing to do: bypassed and no change waiting."""
        return self.bypass and self._pending is None

    @property
    def gain(self) -> float:
        return self._gain

    def set(self, sos: np.ndarray | None, gain: float = 1.0) -> None:
        new = np.ascontiguousarray(_IDENTITY if sos is None else sos, dtype=np.float64)
        with self._lock:
            self._pending = (new, float(gain))

    def _run(self, sos: np.ndarray, x: np.ndarray, zi: np.ndarray) -> np.ndarray:
        return sosfilt_rows(sos, x, zi)

    def process(self, x: np.ndarray) -> np.ndarray:
        """x (rows, n) -> filtered (rows, n). Rows may change between calls (state is then reset)."""
        with self._lock:
            pending, self._pending = self._pending, None
        rows, n = x.shape
        if self._zi is None or self._zi.shape != (rows, self._sos.shape[0], 2):
            self._zi = np.zeros((rows, self._sos.shape[0], 2))
        if pending is None:
            if self.bypass:
                return x
            return self._run(self._sos, x, self._zi) * self._gain
        new_sos, new_gain = pending
        y_old = x if self.bypass else self._run(self._sos, x, self._zi) * self._gain
        zi_new = (self._zi.copy() if self._zi.shape[1] == new_sos.shape[0]
                  else np.zeros((rows, new_sos.shape[0], 2)))
        new_bypass = bool(new_sos.shape[0] == 1 and np.array_equal(new_sos, _IDENTITY) and new_gain == 1.0)
        y_new = x if new_bypass else self._run(new_sos, x, zi_new) * new_gain
        w = np.sin(0.5 * np.pi * (np.arange(n) + 0.5) / n)
        self._sos, self._gain, self._zi, self.bypass = new_sos, new_gain, zi_new, new_bypass
        return w * y_new + np.sqrt(np.maximum(1 - w * w, 0)) * y_old
