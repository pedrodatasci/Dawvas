"""``sosfilt`` for the audio thread: scipy's public ``sosfilt`` spends ~40 µs per call checking
and reshaping (more than the filtering itself on a 1024 block); its inner kernel is called
directly here, with the exact same result. Falls back to the public one if scipy moves it.

State layout: ``(2 channels, sections, 2)``, the kernel's own, in the filter's dtype.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import sosfilt

try:
    from scipy.signal._sosfilt import _sosfilt as _kernel
except ImportError:  # pragma: no cover - a future scipy
    _kernel = None


def prepare(sos: np.ndarray, dtype: type = np.float64) -> np.ndarray:
    """The coefficients as the kernel wants them (C order, one dtype for everything)."""
    return np.ascontiguousarray(sos, dtype=dtype)


def state(sos: np.ndarray) -> np.ndarray:
    return np.zeros((2, sos.shape[0], 2), sos.dtype)


def filt(sos: np.ndarray, x: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Filters ``x`` (1 or 2 channels, n) carrying ``z`` (updated in place); returns a new
    array in ``sos``'s dtype. A mono ``x`` (one row: both channels were the same) runs once
    and both channels' state follow it, exactly as running both would."""
    y = np.array(x, dtype=sos.dtype, order="C")
    rows = y.shape[0]
    if _kernel is not None:
        _kernel(sos, y, z[:rows])
    else:  # pragma: no cover
        y, out = sosfilt(sos, y, axis=1, zi=z[:rows].transpose(1, 0, 2))
        z[:rows] = out.transpose(1, 0, 2)
    if rows == 1:
        z[1] = z[0]
    return y
