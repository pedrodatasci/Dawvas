"""Track commands: a new empty track, duplicate, delete and move (each one undo step)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace

from dawvas.model.project import Clip, Frozen, FxSlot, Project, Track

NEW_NAME = "Faixa"
COPY_SUFFIX = " (cópia)"


@dataclass(eq=False)
class InsertTrack:
    track: Track
    index: int
    text: str

    def redo(self, project: Project) -> None:
        project.tracks.insert(self.index, self.track)

    def undo(self, project: Project) -> None:
        project.tracks.remove(self.track)


@dataclass(eq=False)
class RemoveTrack:
    """The track itself comes back on undo: its pedals, clips and frozen render with it."""

    track: Track
    index: int
    text: str = "Apagar faixa"

    def redo(self, project: Project) -> None:
        project.tracks.remove(self.track)

    def undo(self, project: Project) -> None:
        project.tracks.insert(self.index, self.track)


@dataclass(eq=False)
class MoveTrack:
    track: Track
    old: int
    new: int
    text: str = "Mover faixa"

    def redo(self, project: Project) -> None:
        project.tracks.remove(self.track)
        project.tracks.insert(self.new, self.track)

    def undo(self, project: Project) -> None:
        project.tracks.remove(self.track)
        project.tracks.insert(self.old, self.track)


def _free_name(project: Project, base: str) -> str:
    """``base`` if no track has it, else ``base 2``, ``base 3``..."""
    names = {t.name for t in project.tracks}
    if base not in names:
        return base
    n = 2
    while f"{base} {n}" in names:
        n += 1
    return f"{base} {n}"


def _below(project: Project, track: Track | None) -> int:
    return project.tracks.index(track) + 1 if track in project.tracks else len(project.tracks)


def new_track(project: Project, after: Track | None = None) -> InsertTrack:
    """An empty track under ``after`` (the selected one), or at the bottom."""
    name = _free_name(project, f"{NEW_NAME} {len(project.tracks) + 1}")
    return InsertTrack(Track(name), _below(project, after), "Nova faixa")


def _copy_clips(clips: list[Clip]) -> list[Clip]:
    return [replace(c) for c in clips]


def _copy_fx(fx: list[FxSlot]) -> list[FxSlot]:
    """New slots (so each copy keeps its own live effect state), same knobs and switches;
    the AFINADOR's hand-set notes live in ``params`` too, so it is copied deep."""
    return [FxSlot(s.kind, copy.deepcopy(s.params), s.bypass) for s in fx]


def duplicate_track(project: Project, track: Track) -> InsertTrack | None:
    """A copy right under ``track``: clips (pointing to the same files), pedals, fader, pan,
    mute/solo, and a frozen render with what it was made from."""
    if track not in project.tracks:
        return None
    frozen = track.frozen
    twin = Track(
        _free_name(project, track.name + COPY_SUFFIX),
        _copy_clips(track.clips),
        track.volume_db,
        track.pan,
        track.mute,
        track.solo,
        _copy_fx(track.fx),
        Frozen(_copy_clips(frozen.clips), _copy_fx(frozen.fx)) if frozen else None,
    )
    return InsertTrack(twin, _below(project, track), "Duplicar faixa")


def remove_track(project: Project, track: Track) -> RemoveTrack | None:
    if track not in project.tracks:
        return None
    return RemoveTrack(track, project.tracks.index(track))


def move_track(project: Project, track: Track, to: int) -> MoveTrack | None:
    """``track`` to position ``to`` (clamped to the list); None when it would not move."""
    if track not in project.tracks:
        return None
    old = project.tracks.index(track)
    new = min(max(to, 0), len(project.tracks) - 1)
    return MoveTrack(track, old, new) if new != old else None
