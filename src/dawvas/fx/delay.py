"""ECO DIGITAL: delay in the style of a DD-5. E.LEVEL (how loud the repeats), F.BACK (how
many), D.TIME (40 ms - 1.5 s on one log knob: the DD-5's time ranges are there because its
pot can't cover that span finely) and MODO: normal, or modulado (a slow chorus on the
repeats). Each repeat goes once more through a gentle low-pass, so it darkens as it fades,
and the sync key still locks D.TIME to the project's BPM. (The DD-5's "hold" needs a foot on
it while playing: without automation it would only freeze silence, so it is left out.)

In numpy (not ``pedalboard.Delay``: changing its time while playing clicks on every block):
the read head glides sample by sample, like tape, so turning D.TIME bends the pitch of the
repeats a little and never clicks. Vectorized: a chunk never exceeds the shortest delay, so
every sample it reads was written by an earlier chunk, and the feedback needs no per-sample
loop.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

import numpy as np
from scipy.signal import butter

from dawvas.fx.base import Effect
from dawvas.fx.filters import filt, prepare, state
from dawvas.fx.params import ParamSpec, ramp

MIN_MS, MAX_MS = 40.0, 1500.0
SYNC_MAX_MS = 2000.0
SYNC_CHOICES = ("livre", "1/4", "1/8", "1/8 pontuada")  # 0 = free (the D.TIME knob)
SYNC_BEATS = (0.0, 1.0, 0.5, 0.75)
MODES = ("normal", "modulado")
DARK_HZ = 6500.0  # one-pole low-pass each repeat goes through
MOD_MS, MOD_HZ = 1.2, 0.7  # the modulated mode's wobble: +-1.2 ms at 0.7 Hz (~9 cents)


class Delay(Effect):
    kind = "delay"
    title = "ECO DIGITAL"
    SWITCH = ("sync", "sync", SYNC_CHOICES)
    SPECS = (
        ParamSpec("mix", "E.LEVEL", 0.0, 1.0, 0.35),
        ParamSpec("feedback", "F.BACK", 0.0, 0.9, 0.35),
        ParamSpec("time", "D.TIME", MIN_MS, MAX_MS, 350.0, "log", "ms"),
        ParamSpec("mode", "MODO", 0.0, len(MODES) - 1, 0.0, step=1.0, choices=MODES),
    )

    def __init__(self, rate: int) -> None:
        super().__init__(rate)
        self._chunk = int((MIN_MS - MOD_MS - 1.0) * rate / 1000)  # never reads unwritten
        self._size = int((SYNC_MAX_MS + MOD_MS) * rate / 1000) + 2
        self._buf = np.zeros((2, self._size), np.float32)
        self._dark = prepare(butter(1, DARK_HZ, "lowpass", fs=rate, output="sos"))
        self.reset()

    @classmethod
    def resolve(cls, params: Mapping[str, float], bpm: float) -> dict[str, float]:
        values = dict(params)
        sync = int(values.pop("sync", 0))
        if 0 < sync < len(SYNC_BEATS):
            values["time"] = min(SYNC_BEATS[sync] * 60_000.0 / bpm, SYNC_MAX_MS)
        return values

    def set_targets(self, values: Mapping[str, float], bypass: bool, immediate: bool) -> None:
        super().set_targets(values, bypass, immediate)
        time = self.params["time"]
        time.target = min(max(values.get("time", time.target), MIN_MS), SYNC_MAX_MS)
        if immediate:
            time.value = time.target

    def reset(self) -> None:
        self._buf.fill(0.0)
        self._w = 0
        self._phase = 0.0  # of the modulation, in cycles
        self._dark_z = state(self._dark)

    def _process(self, block: np.ndarray) -> np.ndarray:
        n, p, rate = block.shape[1], self.params, self.rate
        t0, t1 = p["time"].step(n, rate)
        f0, f1 = p["feedback"].step(n, rate)
        m0, m1 = p["mix"].step(n, rate)
        d0, d1 = p["mode"].step(n, rate)  # glides 0 -> 1: the wobble fades in
        delay = np.asarray(ramp(t0 * rate / 1000, t1 * rate / 1000, n), np.float64)
        if d0 or d1:
            cycles = self._phase + np.arange(1, n + 1) * (MOD_HZ / rate)
            depth = np.asarray(ramp(d0, d1, n), np.float64) * (MOD_MS * rate / 1000)
            delay = delay + depth * np.sin(2 * np.pi * cycles)
            self._phase = float(cycles[-1] % 1.0)
        delay = np.broadcast_to(delay, (n,))
        feedback = np.broadcast_to(np.asarray(ramp(f0, f1, n), np.float32), (n,))
        wet = np.empty_like(block)
        done = 0
        while done < n:
            k = min(n - done, self._chunk)
            written = self._w + np.arange(k)
            read = written - delay[done : done + k]
            i0 = np.floor(read)
            frac = (read - i0).astype(np.float32)
            i0 = i0.astype(np.int64) % self._size
            i1 = (i0 + 1) % self._size
            echo = self._buf[:, i0] * (1.0 - frac) + self._buf[:, i1] * frac
            echo = filt(self._dark, echo, self._dark_z).astype(np.float32)
            self._buf[:, written % self._size] = (
                block[:, done : done + k] + echo * feedback[done : done + k]
            )
            wet[:, done : done + k] = echo
            self._w = (self._w + k) % self._size
            done += k
        return block + wet * ramp(m0, m1, n)

    @property
    def tail_seconds(self) -> float:
        time = self.params["time"].target / 1000
        feedback = self.params["feedback"].target
        if feedback <= 0.001:
            return time
        return min(time * math.log(1e-3) / math.log(feedback), 10.0)  # repeats down 60 dB
