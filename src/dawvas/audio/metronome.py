"""Metronome click: generated once on the UI thread, added to the live output only.

Exports never hear it (it is not part of the ``MixSnapshot``). The audio thread only adds
slices of two precomputed sounds, so it never allocates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

CLICK_MS = 35.0
ACCENT_HZ = 1760.0  # beat 1
BEAT_HZ = 1175.0  # other beats
DEFAULT_DB = -6.0
VOLUME_RANGE = (-30.0, 0.0)
PEAK = 0.5  # at 0 dB: the click sits on top of the (limited) mix, so it stays below it


def _tick(rate: int, hz: float, gain: float) -> np.ndarray:
    n = int(CLICK_MS / 1000 * rate)
    t = np.arange(n) / rate
    attack = np.minimum(1.0, t / 0.001)  # 1 ms: a click, not a crack
    decay = np.exp(-t / 0.008)
    return (gain * attack * decay * np.sin(2 * np.pi * hz * t)).astype(np.float32)


@dataclass(frozen=True, slots=True, eq=False)
class Click:
    beat: float  # frames per beat
    beats_per_bar: int
    accent: np.ndarray  # mono
    normal: np.ndarray

    @classmethod
    def make(cls, rate: int, bpm: float, beats_per_bar: int, volume_db: float) -> Click:
        gain = PEAK * 10 ** (volume_db / 20)
        return cls(
            60.0 / bpm * rate,
            beats_per_bar,
            _tick(rate, ACCENT_HZ, gain),
            _tick(rate, BEAT_HZ, gain * 0.6),
        )

    def add(self, out: np.ndarray, pos: int) -> None:
        """Adds every click that sounds in ``[pos, pos + n)`` to ``out`` (channels, n)."""
        n = out.shape[1]
        length = self.accent.shape[0]
        first = max(0, math.ceil((pos - length + 1) / self.beat))
        k = first
        while True:
            start = round(k * self.beat)
            if start >= pos + n:
                return
            sound = self.accent if k % self.beats_per_bar == 0 else self.normal
            a, b = max(pos, start), min(pos + n, start + length)
            if a < b:
                out[:, a - pos : b - pos] += sound[a - start : b - start]
            k += 1
