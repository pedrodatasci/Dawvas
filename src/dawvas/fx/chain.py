"""Per-track effect chains, and the bank that keeps each pedal's state alive.

The snapshot is rebuilt after every edit, but delay lines and reverb tails must not be cut
by turning a knob: :class:`EffectBank` keeps one :class:`Effect` per ``FxSlot`` (by identity)
and only updates its targets. An export uses a fresh bank, so it starts from silence.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from dawvas.clean import CLEANERS
from dawvas.fx.base import Effect
from dawvas.fx.compressor import Compressor
from dawvas.fx.delay import Delay
from dawvas.fx.drive import Drive
from dawvas.fx.eq import Eq
from dawvas.fx.reverb import Reverb
from dawvas.fx.twin_drive import TwinDrive
from dawvas.model.project import FxSlot, Project, Track

EFFECTS: dict[str, type[Effect]] = {
    e.kind: e for e in (Eq, Compressor, Drive, TwinDrive, Delay, Reverb)
}
MAX_SLOTS = 6


@dataclass(frozen=True, slots=True, eq=False)
class FxChain:
    effects: tuple[Effect, ...]

    def process(self, block: np.ndarray) -> np.ndarray:
        for effect in self.effects:
            block = effect.process(block)
        return block

    def reset(self) -> None:
        for effect in self.effects:
            effect.reset()

    @property
    def tail_seconds(self) -> float:
        return sum(e.tail_seconds for e in self.effects if not e.bypass)


class EffectBank:
    def __init__(self, rate: int) -> None:
        self.rate = rate
        self._effects: dict[FxSlot, Effect] = {}

    def chain(self, track: Track, bpm: float) -> FxChain | None:
        effects = []
        for slot in track.fx:
            cls = EFFECTS.get(slot.kind)
            if cls is None:
                continue  # made by a newer version: skipped, but kept in the project
            effect = self._effects.get(slot)
            fresh = effect is None
            if effect is None:
                effect = self._effects[slot] = cls(self.rate)
            effect.set_targets(cls.resolve(slot.params, bpm), slot.bypass, immediate=fresh)
            effects.append(effect)
        return FxChain(tuple(effects)) if effects else None

    def prune(self, project: Project) -> None:
        """Drops the effects of slots that are no longer in the project."""
        alive = {slot for track in project.tracks for slot in track.fx}
        for slot in [s for s in self._effects if s not in alive]:
            del self._effects[slot]


def pedal_class(kind: str) -> type | None:
    """A live effect or a cleaner (both have kind, title, SPECS and SWITCH)."""
    return EFFECTS.get(kind) or CLEANERS.get(kind)


def default_params(kind: str) -> dict[str, float]:
    cls = pedal_class(kind)
    params = {spec.name: spec.default for spec in cls.SPECS}
    if cls.SWITCH is not None:
        params[cls.SWITCH[0]] = 0.0
    params.update(getattr(cls, "EXTRA", {}))  # the EQ's band on/type
    return params
