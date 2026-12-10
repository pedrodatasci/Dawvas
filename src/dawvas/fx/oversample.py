"""4x oversampling around a waveshaper: what the clipping adds above the original Nyquist
is filtered out before coming back down, instead of folding back as harsh, out-of-tune
aliasing. Elliptic low-passes with carried state, so blocks give the same result as one go.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import ellip

from dawvas.fx.filters import filt, prepare, state

FACTOR = 4
PASS_HZ = 20_000.0
ORDER, RIPPLE_DB, STOP_DB = 8, 0.1, 80.0


class Oversampler:
    def __init__(self, rate: int) -> None:
        high = rate * FACTOR
        edge = min(PASS_HZ, 0.45 * rate) / (high / 2)
        self._sos = prepare(ellip(ORDER, RIPPLE_DB, STOP_DB, edge, output="sos"))
        self.reset()

    def reset(self) -> None:
        self._up_z, self._down_z = state(self._sos), state(self._sos)

    def up(self, x: np.ndarray) -> np.ndarray:
        """(1 or 2 channels, n) -> (same, FACTOR * n) at the high rate."""
        stuffed = np.zeros((x.shape[0], x.shape[1] * FACTOR))
        stuffed[:, ::FACTOR] = x * FACTOR
        return filt(self._sos, stuffed, self._up_z)

    def down(self, y: np.ndarray) -> np.ndarray:
        """(1 or 2 channels, FACTOR * n) at the high rate -> (same, n)."""
        return filt(self._sos, y, self._down_z)[:, ::FACTOR]
