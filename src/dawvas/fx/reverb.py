"""CÁLICE: reverb in the style of a Holy Grail pedal: one big REVERB knob and a type key
(salão / placa / mola), plus DURAÇÃO (decay time) and TOM (how dark the tail gets).

Salão and placa are a feedback delay network (``fdn.py``), mola is a dispersive spring model
(``spring.py``); all three take the mono sum and give a stereo tail added to the dry signal.
Changing the type crossfades over one block.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from dawvas.fx.base import Effect
from dawvas.fx.fdn import HALL, PLATE, Fdn
from dawvas.fx.params import ParamSpec, ramp
from dawvas.fx.spring import Spring

MODES = ("salão", "placa", "mola")
DAMP_RANGE = (0.75, 0.05)  # loop low-pass pole at TOM 0 (dark) .. TOM 10 (bright)
SPRING_POLE = (0.6, 0.05)  # the spring's TOM low-pass pole, dark .. bright


class Reverb(Effect):
    kind = "reverb"
    title = "CÁLICE"
    SWITCH = ("mode", "tipo", MODES)
    SPECS = (
        ParamSpec("mix", "REVERB", 0.0, 1.0, 0.35),
        ParamSpec("decay", "DURAÇÃO", 0.6, 8.0, 2.2, "log", "s"),
        ParamSpec("tone", "TOM", 0.0, 1.0, 0.5),
    )

    def __init__(self, rate: int) -> None:
        super().__init__(rate)
        self.engines = (Fdn(rate, HALL), Fdn(rate, PLATE), Spring(rate))
        self.mode = self._next = 0

    def set_targets(self, values: Mapping[str, float], bypass: bool, immediate: bool) -> None:
        super().set_targets(values, bypass, immediate)
        self._next = min(max(int(values.get("mode", self._next)), 0), len(MODES) - 1)
        if immediate and self._next != self.mode:
            self.engines[self.mode].reset()
            self.mode = self._next

    def reset(self) -> None:
        for engine in self.engines:
            engine.reset()

    def _wet(self, mode: int, mono: np.ndarray, decay, tone: float) -> np.ndarray:
        if mode == 2:
            pole = SPRING_POLE[0] + (SPRING_POLE[1] - SPRING_POLE[0]) * tone
            return self.engines[2].process(mono, decay, pole)
        damp = DAMP_RANGE[0] + (DAMP_RANGE[1] - DAMP_RANGE[0]) * tone
        return self.engines[mode].process(mono, decay, damp)

    def _process(self, block: np.ndarray) -> np.ndarray:
        n, p = block.shape[1], self.params
        d0, d1 = p["decay"].step(n, self.rate)
        _, tone = p["tone"].step(n, self.rate)
        m0, m1 = p["mix"].step(n, self.rate)
        decay = ramp(d0, d1, n)
        mono = block.mean(axis=0)
        wet = self._wet(self.mode, mono, decay, tone)
        if self._next != self.mode:  # the old tail fades out; the new type gets its input
            self.engines[self._next].reset()  # faded in (an abrupt start would click)
            fade = np.linspace(0.0, 1.0, n + 1)[1:]
            wet = wet * (1.0 - fade) + self._wet(self._next, mono * fade, decay, tone)
            self.engines[self.mode].reset()
            self.mode = self._next
        return (block + wet * ramp(m0, m1, n)).astype(np.float32)

    @property
    def tail_seconds(self) -> float:
        return self.params["decay"].target + 0.1
