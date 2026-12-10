"""Base class of every effect: parameters, bypass with a click-free crossfade, reset.

Threading: the UI thread only writes ``Param.target`` and ``bypass`` (plain attributes);
everything else, including the pedalboard objects inside, is touched by the audio thread.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

import numpy as np

from dawvas.fx.params import Param, ParamSpec


class Effect:
    kind: ClassVar[str]
    title: ClassVar[str]  # written on the pedal
    SPECS: ClassVar[tuple[ParamSpec, ...]]
    # an extra key on the pedal: (param name, label, choices); the param holds the index
    SWITCH: ClassVar[tuple[str, str, tuple[str, ...]] | None] = None

    def __init__(self, rate: int) -> None:
        self.rate = rate
        self.params = {spec.name: Param(spec) for spec in self.SPECS}
        self.bypass = False  # target, from the footswitch
        self._on = 1.0  # 1 = effect heard, 0 = bypassed (crossfaded over one block)

    @classmethod
    def resolve(cls, params: Mapping[str, float], bpm: float) -> dict[str, float]:
        """Model values -> targets (e.g. a tempo-synced delay time). Default: as they are."""
        return dict(params)

    def set_targets(self, values: Mapping[str, float], bypass: bool, immediate: bool) -> None:
        for name, value in values.items():
            if name in self.params:
                self.params[name].set(value, immediate)
        self.bypass = bypass
        if immediate:
            self._on = 0.0 if bypass else 1.0

    def process(self, block: np.ndarray) -> np.ndarray:
        """(2, frames) in, (2, frames) out. Must not keep a reference to ``block``."""
        target = 0.0 if self.bypass else 1.0
        if self._on == target == 0.0:
            return block  # fully bypassed: costs nothing
        if self._on == 0.0:
            self.reset()  # coming back: don't replay stale delay/reverb memory
        wet = self._process(block)
        if self._on == target:
            return wet
        n = block.shape[1]
        fade = np.linspace(self._on, target, n + 1, dtype=np.float32)[1:]
        self._on = target
        return block + (wet - block) * fade

    def _process(self, block: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    def reset(self) -> None:
        """Forget all internal state (filters, delay lines, reverb tails)."""

    @property
    def tail_seconds(self) -> float:
        """How long it keeps sounding after the input stops (for exports)."""
        return 0.0
