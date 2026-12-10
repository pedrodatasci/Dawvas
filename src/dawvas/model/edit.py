"""Clip editing commands: split, duplicate, delete, trim, fades and gain.

Trim, fades and gain all become one :class:`EditClips`, which swaps whole
:class:`ClipState` values, so undo restores every field exactly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import NamedTuple

from dawvas.model.commands import AddClips, RemoveClips
from dawvas.model.project import Clip, Project, Track

MIN_LENGTH = 1  # a trimmed clip keeps at least one frame
CLIP_GAIN_DB = (-48.0, 24.0)


class ClipState(NamedTuple):
    start: int
    length: int
    source_offset: int
    gain: float
    fade_in: int
    fade_out: int


def state_of(clip: Clip) -> ClipState:
    return ClipState(
        clip.start, clip.length, clip.source_offset, clip.gain, clip.fade_in, clip.fade_out
    )


def apply_state(clip: Clip, state: ClipState) -> None:
    (clip.start, clip.length, clip.source_offset, clip.gain, clip.fade_in, clip.fade_out) = state


def _fit_fades(state: ClipState) -> ClipState:
    """Fades never overlap and never pass the clip's length."""
    fade_in = min(state.fade_in, state.length)
    return state._replace(fade_in=fade_in, fade_out=min(state.fade_out, state.length - fade_in))


@dataclass(eq=False)
class EditClips:
    changes: list[tuple[Clip, ClipState, ClipState]]  # clip, old, new
    text: str = "Editar clipe"

    def redo(self, project: Project) -> None:
        for clip, _, new in self.changes:
            apply_state(clip, new)

    def undo(self, project: Project) -> None:
        for clip, old, _ in self.changes:
            apply_state(clip, old)


def edit_clips(changes: list[tuple[Clip, ClipState]], text: str) -> EditClips | None:
    """``None`` when nothing actually changes (e.g. a drag that went back to where it was)."""
    real = [(c, state_of(c), new) for c, new in changes if new != state_of(c)]
    return EditClips(real, text) if real else None


# --- trim, fades, gain (each returns the clip's new state) ------------------------------------


def trim_start(clip: Clip, frame: int) -> ClipState:
    """Moves the left edge to ``frame``; can't reveal audio before the source's start."""
    lowest = max(0, clip.start - clip.source_offset)
    frame = min(max(frame, lowest), clip.end - MIN_LENGTH)
    shift = frame - clip.start
    s = state_of(clip)
    return _fit_fades(
        s._replace(start=frame, length=s.length - shift, source_offset=s.source_offset + shift)
    )


def trim_end(clip: Clip, frame: int, source_frames: int) -> ClipState:
    """Moves the right edge to ``frame``; can't pass the end of the source."""
    highest = clip.start + source_frames - clip.source_offset
    frame = min(max(frame, clip.start + MIN_LENGTH), highest)
    return _fit_fades(state_of(clip)._replace(length=frame - clip.start))


def set_fade_in(clip: Clip, frames: int) -> ClipState:
    return state_of(clip)._replace(fade_in=min(max(0, frames), clip.length - clip.fade_out))


def set_fade_out(clip: Clip, frames: int) -> ClipState:
    return state_of(clip)._replace(fade_out=min(max(0, frames), clip.length - clip.fade_in))


def gain_to_db(gain: float) -> float:
    return 20.0 * math.log10(gain) if gain > 0 else CLIP_GAIN_DB[0]


def gain_db(clip: Clip) -> float:
    return gain_to_db(clip.gain)


def with_gain_db(clip: Clip, db: float) -> ClipState:
    db = min(max(db, CLIP_GAIN_DB[0]), CLIP_GAIN_DB[1])
    return state_of(clip)._replace(gain=10.0 ** (db / 20.0) if abs(db) > 1e-9 else 1.0)


# --- split -------------------------------------------------------------------------------------


@dataclass(eq=False)
class SplitClips:
    splits: list[tuple[Track, Clip, ClipState, ClipState, Clip]]  # track, left, old, new, right
    text: str = "Cortar clipes"

    @property
    def pieces(self) -> list[Clip]:
        return [c for _, left, _, _, right in self.splits for c in (left, right)]

    def redo(self, project: Project) -> None:
        for track, left, _, new, right in self.splits:
            apply_state(left, new)
            track.clips.insert(track.clips.index(left) + 1, right)

    def undo(self, project: Project) -> None:
        for track, left, old, _, right in reversed(self.splits):
            track.clips.remove(right)
            apply_state(left, old)


def split_clips(project: Project, clips: list[Clip], frame: int) -> SplitClips | None:
    """Cuts every clip that has ``frame`` strictly inside it; the fade-in stays on the left
    piece, the fade-out goes to the right one. ``None`` if nothing is cut."""
    splits = []
    for track in project.tracks:
        for clip in track.clips:
            if clip not in clips or not clip.start < frame < clip.end:
                continue
            cut = frame - clip.start
            old = state_of(clip)
            new = _fit_fades(old._replace(length=cut, fade_out=0))
            right = replace(  # same name and color
                clip,
                start=frame,
                length=clip.length - cut,
                source_offset=clip.source_offset + cut,
                fade_in=0,
                fade_out=min(clip.fade_out, clip.length - cut),
            )
            splits.append((track, clip, old, new, right))
    return SplitClips(splits) if splits else None


def clips_at(project: Project, frame: int) -> list[Clip]:
    return [c for t in project.tracks for c in t.clips if c.start < frame < c.end]


# --- duplicate and delete ---------------------------------------------------------------------


def duplicate_clips(project: Project, clips: list[Clip]) -> AddClips | None:
    """Copies the clips right after the selection, on the same tracks, keeping their spacing."""
    placed = [(t, c) for t in project.tracks for c in t.clips if c in clips and c.length > 0]
    if not placed:
        return None
    span = max(c.end for _, c in placed) - min(c.start for _, c in placed)
    copies = [(t, replace(c, start=c.start + span)) for t, c in placed]
    return AddClips(copies, [], text="Duplicar clipes")


def remove_clips(project: Project, clips: list[Clip]) -> RemoveClips | None:
    removals = [(t, c) for t in project.tracks for c in t.clips if c in clips]
    return RemoveClips(removals) if removals else None
