"""Spring reverb: two springs (left, right), each a feedback loop with dispersion inside.

A real spring delays high and low frequencies differently, so every echo is a little chirp
(the "drip"/"boing" of a guitar amp's spring tank). Here each loop is: input + feedback ->
a long chain of allpass filters (all frequencies pass, but with frequency-dependent delay:
the chirp) -> low-pass (springs are dark) -> a delay of tens of ms -> back to the input.

The loop delay is longer than any block, so the whole block is one vectorized pass, and the
filter states carry over: any block size gives the same result.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter

from dawvas.fx.filters import filt

SPRINGS_MS = (37.0, 46.7)  # loop delay of each spring (left, right): their echo spacing
STAGES = 48  # first-order allpasses per spring, paired into biquads
DISPERSION = -0.62  # allpass coefficient: negative delays the lows more (a falling chirp)
LOW_CUT_HZ = 180.0  # springs barely carry bass (and bass in a spring is mud)
HIGH_CUT_HZ = 5000.0  # nor much treble; TOM darkens it further (a one-pole in the loop)
GAIN = 1.6  # output level, about as loud as the hall for the same REVERB knob


def _dispersion_sos() -> np.ndarray:
    a = DISPERSION
    section = [a * a, 2 * a, 1.0, 1.0, 2 * a, a * a]  # ((a + z^-1) / (1 + a z^-1))^2
    return np.array([section] * (STAGES // 2))


class Spring:
    def __init__(self, rate: int) -> None:
        self.rate = rate
        self.lengths = [round(ms * rate / 1000) for ms in SPRINGS_MS]
        self.fixed = np.vstack(
            [
                butter(2, LOW_CUT_HZ, "highpass", fs=rate, output="sos"),
                butter(2, HIGH_CUT_HZ, "lowpass", fs=rate, output="sos"),
                _dispersion_sos(),
            ]
        )
        self._tone = 0.0
        self._sos = self.fixed  # + the tone low-pass, set on the first block
        self.reset()

    def reset(self) -> None:
        self.bufs = [np.zeros(n) for n in self.lengths]
        self.w = [0, 0]
        self.z = np.zeros((2, self.fixed.shape[0] + 1, 2))  # springs x sections x 2
        self._tone = 0.0

    def process(self, x: np.ndarray, decay_s: np.ndarray | float, tone: float) -> np.ndarray:
        """``x`` mono (frames,) -> wet (2, frames)."""
        step = min(self.lengths)
        if x.size > step:  # a loop can only run ahead by its own length
            parts = []
            for a in range(0, x.size, step):
                d = decay_s if np.ndim(decay_s) == 0 else decay_s[a : a + step]
                parts.append(self.process(x[a : a + step], d, tone))
            return np.concatenate(parts, axis=1)
        if tone != self._tone:  # a one-pole low-pass: its memory is pole x last output
            if self._tone > 0:
                self.z[:, -1, 0] *= tone / self._tone  # same last output, new pole
            self._tone = tone
            self._sos = np.vstack([self.fixed, [1.0 - tone, 0, 0, 1.0, -tone, 0]])
        n = x.size
        decay = np.asarray(decay_s, np.float64)
        v = np.empty((2, n))
        idx = []
        for s, length in enumerate(self.lengths):  # input + what came round `length` ago
            idx.append((self.w[s] + np.arange(n)) % length)
            gain = 10.0 ** (-3.0 * length / (decay * self.rate))
            v[s] = x + gain * self.bufs[s][idx[s]]
        v = filt(self._sos, v, self.z)  # both springs, all filters
        for s, length in enumerate(self.lengths):
            self.bufs[s][idx[s]] = v[s]
            self.w[s] = (self.w[s] + n) % length
        return v * GAIN
