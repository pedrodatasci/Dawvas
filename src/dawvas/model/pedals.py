"""Pedal edits on a track's chain: add, remove, reorder, turn knobs (bypass is a SetParam)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from dawvas.model.project import FxSlot, Project, Track

MAX_PEDALS = 6
TURN = "Ajustar pedal"  # the undo text of a knob turn (they merge); a preset has its own
CLEANER_KINDS = frozenset({"voice_clean", "guitar_clean"})
TUNER = "tuner"
OFFLINE_KINDS = CLEANER_KINDS | {TUNER}  # = dawvas.clean.CLEANERS (a test checks it)


def offline_of(track: Track) -> list[FxSlot]:
    """The track's offline pedals (processed in the background, in order): a cleaner and/or
    the tuner, always at the front of the chain."""
    slots = []
    for slot in track.fx:
        if slot.kind not in OFFLINE_KINDS:
            break
        slots.append(slot)
    return slots


def cleaner_of(track: Track) -> FxSlot | None:
    """The track's cleaner pedal: at most one, always first in the chain."""
    return track.fx[0] if track.fx and track.fx[0].kind in CLEANER_KINDS else None


def can_add(track: Track, kind: str) -> bool:
    """Room in the chain, and at most one cleaner and one tuner."""
    if len(track.fx) >= MAX_PEDALS:
        return False
    if kind in CLEANER_KINDS:
        return cleaner_of(track) is None
    return kind != TUNER or all(s.kind != TUNER for s in offline_of(track))


@dataclass(eq=False)
class AddPedal:
    track: Track
    slot: FxSlot
    index: int
    text: str = "Adicionar pedal"

    def redo(self, project: Project) -> None:
        self.track.fx.insert(self.index, self.slot)

    def undo(self, project: Project) -> None:
        self.track.fx.remove(self.slot)


def add_pedal(track: Track, kind: str, params: dict[str, float]) -> AddPedal | None:
    """At the end of the chain; a cleaner at the very front, the tuner right after it (so the
    voice is cleaned, then tuned). ``None`` when :func:`can_add` says no."""
    if not can_add(track, kind):
        return None
    slot = FxSlot(kind, dict(params))
    if kind in CLEANER_KINDS:
        return AddPedal(track, slot, 0, "Adicionar limpeza")
    if kind == TUNER:
        return AddPedal(track, slot, len(offline_of(track)), "Adicionar afinador")
    return AddPedal(track, slot, len(track.fx))


@dataclass(eq=False)
class RemovePedal:
    track: Track
    slot: FxSlot
    text: str = "Remover pedal"

    def redo(self, project: Project) -> None:
        self._index = self.track.fx.index(self.slot)
        self.track.fx.remove(self.slot)

    def undo(self, project: Project) -> None:
        self.track.fx.insert(self._index, self.slot)


@dataclass(eq=False)
class MovePedal:
    track: Track
    slot: FxSlot
    old: int
    new: int
    text: str = "Mover pedal"

    def redo(self, project: Project) -> None:
        self.track.fx.remove(self.slot)
        self.track.fx.insert(self.new, self.slot)

    def undo(self, project: Project) -> None:
        self.track.fx.remove(self.slot)
        self.track.fx.insert(self.old, self.slot)


def move_pedal(track: Track, slot: FxSlot, new: int) -> MovePedal | None:
    """Offline pedals never move, and nothing goes in front of them."""
    if slot.kind in OFFLINE_KINDS:
        return None
    old = track.fx.index(slot)
    new = min(max(new, len(offline_of(track))), len(track.fx) - 1)
    return MovePedal(track, slot, old, new) if new != old else None


@dataclass(eq=False)
class SetPedalParams:
    """Knobs (one, while turning) or a whole preset (all at once)."""

    slot: FxSlot
    old: dict[str, float]
    new: dict[str, float]
    text: str = TURN

    def redo(self, project: Project) -> None:
        self.slot.params.update(self.new)

    def undo(self, project: Project) -> None:
        for key, value in self.old.items():
            if math.isnan(value):  # it was not there (a note target set in the tuner's editor)
                self.slot.params.pop(key, None)
            else:
                self.slot.params[key] = value

    def try_merge(self, other: object) -> bool:
        """Turning one knob (or dragging one EQ band) is one undo step; presets never merge."""
        if (
            isinstance(other, SetPedalParams)
            and other.slot is self.slot
            and other.new.keys() == self.new.keys()
            and self.text == other.text == TURN
        ):
            self.new = other.new
            return True
        return False


def set_pedal_params(
    slot: FxSlot, values: dict[str, float], text: str = TURN
) -> SetPedalParams | None:
    """None when nothing changes. A key the slot does not have yet is added (and removed
    again on undo)."""
    old = {k: slot.params.get(k, math.nan) for k in values}
    changed = any(k not in slot.params or old[k] != v for k, v in values.items())
    return SetPedalParams(slot, old, dict(values), text) if changed else None
