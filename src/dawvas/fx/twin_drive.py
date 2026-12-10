"""MÉDICO & MONSTRO: two drives in one pedal, in the style of a Jekyll & Hyde, each with its
own footswitch; both on = MÉDICO into MONSTRO.

MÉDICO is a Tube Screamer-style overdrive: the guitar passes clean and only the mids, with
the gain, are clipped and added back (``x + clip(gain * highpass720(x))``), so the bass stays
tight and the chords stay clear; TOM is a low-pass (800 Hz - 6 kHz). MONSTRO is a distortion:
a tighter input (high-pass 100 Hz), more gain, a harder clip, a low-pass for the fizz, then
GRAVE and AGUDO shelves (+-12 dB). The clipping runs 4x oversampled (``oversample.py``).
Switching a side crossfades over one block. A mono take (both channels the same, the usual
voice or guitar) is worked on once and copied: the same result at half the cost.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

import numpy as np
from scipy.signal import butter

from dawvas.fx.base import Effect
from dawvas.fx.eq import HIGH12, HIGH_SHELF, LOW_SHELF, coefficients
from dawvas.fx.filters import filt, prepare, state
from dawvas.fx.oversample import Oversampler
from dawvas.fx.params import ParamSpec, ramp

MEDICO_GAIN_DB = 41.0
MEDICO_MID_HZ = 720.0
MEDICO_TONE = (800.0, 6000.0)
DIODE = 0.5  # where MÉDICO's clipping levels off
MONSTRO_GAIN_DB = (6.0, 54.0)
MONSTRO_TIGHT_HZ, MONSTRO_FIZZ_HZ = 100.0, 6500.0
BASS_HZ, TREBLE_HZ, SHELF_Q = 120.0, 2500.0, 0.71


class TwinDrive(Effect):
    kind = "twin_drive"
    title = "MÉDICO & MONSTRO"
    SPECS = (
        ParamSpec("a_drive", "DRIVE", 0.0, 1.0, 0.4),
        ParamSpec("a_tone", "TOM", 0.0, 1.0, 0.5),
        ParamSpec("a_level", "VOLUME", -24.0, 6.0, -3.0, "lin", "dB"),
        ParamSpec("b_drive", "DRIVE", 0.0, 1.0, 0.5),
        ParamSpec("b_bass", "GRAVE", -12.0, 12.0, 0.0, "lin", "dB"),
        ParamSpec("b_treble", "AGUDO", -12.0, 12.0, 0.0, "lin", "dB"),
        ParamSpec("b_level", "VOLUME", -24.0, 6.0, -12.0, "lin", "dB"),
    )
    EXTRA: ClassVar[dict[str, float]] = {"a_on": 1.0, "b_on": 0.0}  # the two footswitches
    SIDES = (("a_on", "MÉDICO"), ("b_on", "MONSTRO"))

    def __init__(self, rate: int) -> None:
        super().__init__(rate)
        self.medico, self.monstro = _Medico(rate), _Monstro(rate)
        self._side_target = dict(self.EXTRA)
        self._side_on = dict(self.EXTRA)

    def set_targets(self, values: Mapping[str, float], bypass: bool, immediate: bool) -> None:
        super().set_targets(values, bypass, immediate)
        for name in self._side_target:
            self._side_target[name] = 1.0 if values.get(name, self._side_target[name]) else 0.0
            if immediate:
                self._side_on[name] = self._side_target[name]

    def reset(self) -> None:
        self.medico.reset()
        self.monstro.reset()

    def _process(self, block: np.ndarray) -> np.ndarray:
        n, rate = block.shape[1], self.rate
        values = {name: param.step(n, rate) for name, param in self.params.items()}
        mono = np.array_equal(block[0], block[1])  # a mono take: work on one channel
        x = block[:1].astype(np.float64) if mono else block.astype(np.float64)
        x = self._side("a_on", x, self.medico, values)
        x = self._side("b_on", x, self.monstro, values)
        return np.repeat(x, 2, axis=0).astype(np.float32) if mono else x.astype(np.float32)

    def _side(self, name: str, x: np.ndarray, side, values) -> np.ndarray:
        on, target = self._side_on[name], self._side_target[name]
        if on == target == 0.0:
            return x
        if on == 0.0:
            side.reset()  # coming back: no stale filter memory
        wet = side.process(x, values)
        if on == target:
            return wet
        self._side_on[name] = target
        fade = np.linspace(on, target, x.shape[1] + 1)[1:]
        return x + (wet - x) * fade


class _Medico:
    def __init__(self, rate: int) -> None:
        self.rate = rate
        self._mid = prepare(butter(1, MEDICO_MID_HZ, "highpass", fs=rate, output="sos"))
        self._over = Oversampler(rate)
        self._tone_at = -1.0
        self._tone = self._mid
        self.reset()

    def reset(self) -> None:
        self._mid_z = state(self._mid)
        self._tone_z = state(self._mid)  # one section too
        self._over.reset()

    def process(self, x: np.ndarray, values) -> np.ndarray:
        n = x.shape[1]
        (d0, d1), (_, tone), (l0, l1) = (values[k] for k in ("a_drive", "a_tone", "a_level"))
        mid = filt(self._mid, x, self._mid_z)
        mid *= ramp(_db(d0 * MEDICO_GAIN_DB), _db(d1 * MEDICO_GAIN_DB), n)
        clipped = self._over.down(DIODE * np.tanh(self._over.up(mid) / DIODE))
        if tone != self._tone_at:
            self._tone_at = tone
            hz = MEDICO_TONE[0] * (MEDICO_TONE[1] / MEDICO_TONE[0]) ** tone
            self._tone = prepare(
                coefficients(HIGH12, np.array([hz]), np.zeros(1), np.array([0.71]), self.rate)[0]
            )
        y = filt(self._tone, x + clipped, self._tone_z)
        return y * ramp(_db(l0), _db(l1), n)


class _Monstro:
    def __init__(self, rate: int) -> None:
        self.rate = rate
        self._tight = prepare(butter(2, MONSTRO_TIGHT_HZ, "highpass", fs=rate, output="sos"))
        self._fizz = prepare(butter(2, MONSTRO_FIZZ_HZ, "lowpass", fs=rate, output="sos"))
        self._over = Oversampler(rate)
        self._shelves_at = (np.nan, np.nan)
        self._shelves = np.zeros((2, 6))
        self.reset()

    def reset(self) -> None:
        self._tight_z = state(self._tight)
        self._fizz_z = state(self._fizz)
        self._shelf_z = state(self._shelves)
        self._over.reset()

    def process(self, x: np.ndarray, values) -> np.ndarray:
        n = x.shape[1]
        d0, d1 = values["b_drive"]
        bass, treble = values["b_bass"][1], values["b_treble"][1]
        l0, l1 = values["b_level"]
        lo, hi = MONSTRO_GAIN_DB
        u = filt(self._tight, x, self._tight_z)
        u *= ramp(_db(lo + d0 * (hi - lo)), _db(lo + d1 * (hi - lo)), n)
        up = self._over.up(u)
        y = self._over.down(up / np.sqrt(np.sqrt(1.0 + up**4)))  # x / (1 + x^4)^(1/4)
        y = filt(self._fizz, y, self._fizz_z)
        if (bass, treble) != self._shelves_at:  # new coefficients, same filter memory
            self._shelves_at = (bass, treble)
            low = coefficients(
                LOW_SHELF, np.array([BASS_HZ]), np.array([bass]), np.array([SHELF_Q]), self.rate
            )
            high = coefficients(
                HIGH_SHELF,
                np.array([TREBLE_HZ]),
                np.array([treble]),
                np.array([SHELF_Q]),
                self.rate,
            )
            self._shelves = prepare(np.concatenate([low[0], high[0]]))
        y = filt(self._shelves, y, self._shelf_z)
        return y * ramp(_db(l0), _db(l1), n)


def _db(db: float) -> float:
    return 10.0 ** (db / 20.0)
