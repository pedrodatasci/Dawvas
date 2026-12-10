"""Hall and plate reverbs: a feedback delay network (FDN), vectorized in chunks.

Mono in, stereo out. The input goes through a pre-delay and a few allpass diffusers (they
smear a click into a wash), then into 8 delay lines whose outputs are mixed back into their
inputs through an orthogonal (Hadamard) matrix: energy is kept, only the per-line gains and
the low-pass in the loop take it away, so the tail decays smoothly and darkens with time,
like a real room.

A chunk never exceeds the shortest line, so everything a chunk reads was written by an
earlier one: each line is read and written as plain slices, no per-sample Python loop, and
any block size gives the same result.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.linalg import hadamard
from scipy.signal import lfilter

LINES = 8
DECAY_FIX = 1.15  # the loop low-pass also shortens the tail: measured, and made up for


@dataclass(frozen=True, slots=True)
class Space:
    lines_ms: tuple[float, ...]  # LINES delay lengths (mutually prime-ish: no common echoes)
    diffusers_ms: tuple[float, ...]  # input allpasses
    diffusion: float  # their gain: higher is denser and faster to build up
    predelay_ms: float
    gain: float  # output level, so every space is about as loud for the same REVERB knob


HALL = Space(
    (43.1, 49.7, 56.3, 62.9, 71.3, 79.1, 87.7, 97.3), (8.3, 6.1, 4.3, 2.9), 0.62, 22.0, 1.4
)
PLATE = Space(
    (13.7, 17.3, 19.9, 23.3, 27.1, 31.7, 35.3, 41.9), (4.7, 3.6, 2.5, 1.7), 0.75, 4.0, 1.1
)


class Allpass:
    """Schroeder allpass with a ``delay``-sample loop. Row by row (rows of ``delay``) it is a
    first-order recursion, so all full rows of a block go through one ``lfilter`` call."""

    def __init__(self, delay: int, gain: float) -> None:
        self.delay, self.gain = delay, gain
        self.reset()

    def reset(self) -> None:
        self._x = np.zeros(self.delay)
        self._y = np.zeros(self.delay)

    def process(self, x: np.ndarray) -> np.ndarray:
        d, g, n = self.delay, self.gain, x.size
        xs = np.concatenate([self._x, x])
        ys = np.concatenate([self._y, np.empty(n)])
        full = n // d * d
        if full:  # y[row] = -g x[row] + x[row-1] + g y[row-1]
            zi = (self._x + g * self._y)[None, :]
            rows, _ = lfilter([-g, 1.0], [1.0, -g], x[:full].reshape(-1, d), axis=0, zi=zi)
            ys[d : d + full] = rows.reshape(-1)
        a = d + full
        ys[a:] = -g * xs[a:] + xs[a - d : d + n - d] + g * ys[a - d : d + n - d]
        self._x, self._y = xs[-d:], ys[-d:]
        return ys[d:]


class Fdn:
    def __init__(self, rate: int, space: Space) -> None:
        self.rate, self.space = rate, space
        self.lengths = [round(ms * rate / 1000) for ms in space.lines_ms]
        self.chunk = min(self.lengths)
        self.size = max(self.lengths) + 1
        self.diffusers = [
            Allpass(round(ms * rate / 1000), space.diffusion) for ms in space.diffusers_ms
        ]
        self.predelay = round(space.predelay_ms * rate / 1000)
        self.mix = hadamard(LINES) / np.sqrt(LINES)
        signs = np.array([1, -1, 1, -1, -1, 1, -1, 1], np.float64)
        self.inputs = signs[:, None] / np.sqrt(LINES)
        odd = np.arange(LINES) % 2
        self.taps = np.stack([np.where(odd == 0, signs, 0), np.where(odd == 1, signs, 0)])
        self.reset()

    def reset(self) -> None:
        self.buf = np.zeros((LINES, self.size))
        self.w = 0  # write position in the buffer
        self.lp_z = np.zeros((LINES, 1))
        self._damp = 0.5
        self.pre = np.zeros(self.predelay)
        for diffuser in self.diffusers:
            diffuser.reset()

    def gains(self, decay_s: np.ndarray | float) -> np.ndarray:
        """Per-line loop gain for a decay time (RT60): each pass loses its share of 60 dB."""
        decay = np.asarray(decay_s, np.float64) * DECAY_FIX
        lengths = np.array(self.lengths, np.float64)[:, None]
        return 10.0 ** (-3.0 * lengths / (decay * self.rate))

    def _read(self, line: int, start: int, k: int) -> np.ndarray:
        end = start + k
        if end <= self.size:
            return self.buf[line, start:end]
        return np.concatenate([self.buf[line, start:], self.buf[line, : end - self.size]])

    def _write(self, data: np.ndarray, k: int) -> None:
        end = self.w + k
        if end <= self.size:
            self.buf[:, self.w : end] = data
        else:
            split = self.size - self.w
            self.buf[:, self.w :] = data[:, :split]
            self.buf[:, : end - self.size] = data[:, split:]

    def process(self, x: np.ndarray, decay_s: np.ndarray | float, damp: float) -> np.ndarray:
        """``x`` mono (frames,) -> wet (2, frames). ``damp`` 0..1: the loop low-pass pole."""
        n = x.size
        pre = np.concatenate([self.pre, x.astype(np.float64)])
        self.pre = pre[n:]
        d = pre[:n]
        for diffuser in self.diffusers:
            d = diffuser.process(d)
        gains = self.gains(decay_s)  # (LINES, 1), or (LINES, frames) while DURAÇÃO moves
        if damp != self._damp:  # the filter's memory is damp x its last output: keep the output
            self.lp_z *= damp / self._damp
            self._damp = damp
        b, a = [1.0 - damp], [1.0, -damp]
        wet = np.empty((2, n))
        out = np.empty((LINES, self.chunk))
        done = 0
        while done < n:
            k = min(self.chunk, n - done)
            o = out[:, :k]
            for i, length in enumerate(self.lengths):
                o[i] = self._read(i, (self.w - length) % self.size, k)
            wet[:, done : done + k] = self.taps @ o
            damped, self.lp_z = lfilter(b, a, o, axis=1, zi=self.lp_z)
            g = gains if gains.shape[1] == 1 else gains[:, done : done + k]
            self._write(self.mix @ (damped * g) + self.inputs * d[done : done + k], k)
            self.w = (self.w + k) % self.size
            done += k
        return wet * self.space.gain
