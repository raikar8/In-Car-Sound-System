"""Low-overhead biquad-cascade filtering for the audio thread.

For a short block, scipy.signal.sosfilt spends most of its time checking, moving and reshaping
its arguments; the filtering itself is a compiled kernel. On the audio thread the arguments
have the same shapes every block, so `sosfilt_rows` calls that kernel directly. At import the
fast path is compared bit for bit with the public function; if the kernel is missing or differs
(a different SciPy), the public function is used instead, with the same results.

Contract: sos (sections, 6) float64; x (rows, n); zi (rows, sections, 2) float64, C-contiguous,
updated in place. Returns the filtered rows as a new array.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter
from scipy.signal import sosfilt as _public

try:                                            # private, but stable across SciPy 1.x
    from scipy.signal._sosfilt import _sosfilt as _kernel
except ImportError:                             # pragma: no cover
    _kernel = None


def _public_rows(sos: np.ndarray, x: np.ndarray, zi: np.ndarray) -> np.ndarray:
    y, z = _public(sos, x, axis=-1, zi=np.moveaxis(zi, 1, 0))
    zi[...] = np.moveaxis(z, 0, 1)
    return y


def _fast_rows(sos: np.ndarray, x: np.ndarray, zi: np.ndarray) -> np.ndarray:
    y = np.array(x, dtype=np.float64, order="C")     # the kernel filters in place
    # The kernel trusts its arguments: a mismatch would write out of bounds, so check the cheap way.
    if (y.ndim != 2 or zi.shape != (y.shape[0], sos.shape[0], 2) or sos.shape[1:] != (6,)
            or zi.dtype != np.float64 or sos.dtype != np.float64
            or not (zi.flags.c_contiguous and sos.flags.c_contiguous)):
        raise ValueError(f"sosfilt_rows: x {y.shape}, sos {sos.shape} {sos.dtype}, zi {zi.shape} {zi.dtype}")
    _kernel(sos, y, zi)
    return y


def _fast_path_is_exact() -> bool:
    if _kernel is None:
        return False
    try:
        rng = np.random.default_rng(0)
        sos = np.ascontiguousarray(butter(6, [0.01, 0.3], btype="band", output="sos"))
        x = rng.standard_normal((3, 257))
        zi_a = rng.standard_normal((3, len(sos), 2))
        zi_b = zi_a.copy()
        return bool(np.array_equal(_fast_rows(sos, x, zi_a), _public_rows(sos, x, zi_b)) and np.array_equal(zi_a, zi_b))
    except Exception:                           # pragma: no cover - any mismatch in the private API
        return False


FAST = _fast_path_is_exact()
sosfilt_rows = _fast_rows if FAST else _public_rows


def new_state(rows: int, sections: int) -> np.ndarray:
    return np.zeros((rows, sections, 2))
