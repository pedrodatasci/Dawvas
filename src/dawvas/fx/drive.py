"""Drive: HPF 80 Hz -> gain -> asymmetric tanh -> tone low-pass (1-8 kHz) -> level."""

from __future__ import annotations

import numpy as np
from scipy.signal import butter

from dawvas.fx.base import Effect
from dawvas.fx.eq import HIGH12, coefficients
from dawvas.fx.filters import filt, prepare, state
from dawvas.fx.params import ParamSpec, ramp

MAX_GAIN_DB = 36.0
SQRT_HALF = 2**-0.5
BIAS = 0.2  # pushes one half of the wave harder: even harmonics, like a real pedal


class Drive(Effect):
    kind = "drive"
    title = "DRIVE"
    SPECS = (
        ParamSpec("drive", "DRIVE", 0.0, 1.0, 0.5),
        ParamSpec("tone", "TOM", 1000.0, 8000.0, 3500.0, "log", "Hz"),
        ParamSpec("volume", "VOLUME", -24.0, 6.0, -6.0, "lin", "dB"),
    )

    def __init__(self, rate: int) -> None:
        super().__init__(rate)
        self._hp = prepare(butter(2, 80.0, "highpass", fs=rate, output="sos"), np.float32)
        self._dc = prepare(butter(1, 10.0, "highpass", fs=rate, output="sos"), np.float32)
        self._tone_hz = 0.0
        self._tone = self._hp  # replaced on the first block
        self.reset()

    def reset(self) -> None:
        self._hp_z, self._dc_z = state(self._hp), state(self._dc)
        self._tone_z = state(self._dc)  # 2nd order low-pass: one section too

    def _process(self, block: np.ndarray) -> np.ndarray:
        n, p = block.shape[1], self.params
        d0, d1 = p["drive"].step(n, self.rate)
        _, tone = p["tone"].step(n, self.rate)
        v0, v1 = p["volume"].step(n, self.rate)

        x = filt(self._hp, block, self._hp_z)
        x *= ramp(_db(d0 * MAX_GAIN_DB), _db(d1 * MAX_GAIN_DB), n)
        y = np.tanh(x + np.float32(BIAS)) - np.float32(np.tanh(BIAS))  # the bias adds DC...
        y = filt(self._dc, y, self._dc_z)  # ...removed here
        if tone != self._tone_hz:  # new coefficients, same filter memory
            self._tone_hz = tone
            # the cookbook low-pass at Q 1/sqrt(2) is the 2nd order Butterworth (7x cheaper)
            sos = coefficients(HIGH12, np.array([tone]), np.zeros(1), np.array([SQRT_HALF]),
                               self.rate)[0]  # fmt: skip
            self._tone = prepare(sos, np.float32)
        y = filt(self._tone, y, self._tone_z)
        y *= ramp(_db(v0), _db(v1), n)
        return y.astype(np.float32)


def _db(db: float) -> float:
    return 10.0 ** (db / 20.0)
