"""ESPREMEDOR: compressor pedal in the style of a Dyna Comp, for guitar and voice.

COMPRESSÃO lowers the threshold (0 to -36 dB, ratio 4:1) and adds back about the level it
takes (so turning it up evens the playing out instead of just making it quieter), ATAQUE is
how long a strum's pick gets through before the squeeze (1-50 ms: slow keeps the attack),
VOLUME trims the output. ``pedalboard.Compressor`` does the work (release 150 ms); while a
knob turns its settings move every 64 samples, so the gain never steps. Its channels are not
linked: a mono take (the usual voice or guitar) is the same on both sides anyway.
"""

from __future__ import annotations

import numpy as np
import pedalboard

from dawvas.fx.base import Effect
from dawvas.fx.params import ParamSpec, ramp

RATIO = 4.0
MAX_SQUEEZE_DB = 36.0
MAKEUP = 0.4  # of the reduction at the threshold, given back as gain
RELEASE_MS = 150.0
STEP = 64  # samples between settings while a knob turns
PREPARE = 1 << 15  # bigger than any block the engine or an export sends


class Compressor(Effect):
    kind = "compressor"
    title = "ESPREMEDOR"
    SPECS = (
        ParamSpec("amount", "COMPRESSÃO", 0.0, 1.0, 0.5),
        ParamSpec("attack", "ATAQUE", 1.0, 50.0, 10.0, "log", "ms"),
        ParamSpec("volume", "VOLUME", -12.0, 12.0, 0.0, "lin", "dB"),
    )

    def __init__(self, rate: int) -> None:
        super().__init__(rate)
        self._comp = pedalboard.Compressor(0.0, RATIO, 10.0, RELEASE_MS)
        # pedalboard prepares again (forgetting its envelope) on any block bigger than the
        # biggest so far, and a knob turning mixes 64-sample calls with whole blocks: prepare
        # it once, here (not on the audio thread), for more than any block will be
        self._comp(np.zeros((2, PREPARE), np.float32), rate, reset=False)

    def reset(self) -> None:
        self._comp.reset()  # clears the envelope, stays prepared

    def _set(self, amount: float, attack: float) -> None:
        self._comp.threshold_db = -MAX_SQUEEZE_DB * amount
        self._comp.attack_ms = attack

    def _process(self, block: np.ndarray) -> np.ndarray:
        n, p, rate = block.shape[1], self.params, self.rate
        a0, a1 = p["amount"].step(n, rate)
        t0, t1 = p["attack"].step(n, rate)
        v0, v1 = p["volume"].step(n, rate)
        x = np.ascontiguousarray(block, np.float32)
        if a0 == a1 and t0 == t1:
            self._set(a1, t1)
            out = self._comp(x, rate, reset=False)
        else:
            parts = []
            for i in range(0, n, STEP):
                k = min(STEP, n - i)
                f = (i + k) / n
                self._set(a0 + (a1 - a0) * f, t0 + (t1 - t0) * f)
                parts.append(self._comp(x[:, i : i + k], rate, reset=False))
            out = np.concatenate(parts, axis=1)
        gain = ramp(_gain_db(a0, v0), _gain_db(a1, v1), n)
        return (out * np.asarray(gain, np.float32)).astype(np.float32)


def _gain_db(amount: float, volume_db: float) -> float:
    makeup = MAKEUP * MAX_SQUEEZE_DB * amount * (1 - 1 / RATIO)
    return 10.0 ** ((makeup + volume_db) / 20.0)
