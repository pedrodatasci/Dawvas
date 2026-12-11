"""Every user edit as a command with ``redo``/``undo`` on a :class:`Project`.

Pure Python on purpose (model/ never imports Qt): ``ui/undo.py`` wraps each command in a
``QUndoCommand`` for the ``QUndoStack``. ``text`` is shown in the Edit menu (pt-BR).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from dawvas.model.project import Clip, FxSlot, Project, Source, Track


class Command(Protocol):
    text: str

    def redo(self, project: Project) -> None: ...

    def undo(self, project: Project) -> None: ...


@dataclass(eq=False)
class AddClips:
    placements: list[tuple[Track, Clip]]
    new_tracks: list[Track]
    text: str = "Adicionar áudio"

    def redo(self, project: Project) -> None:
        project.tracks.extend(self.new_tracks)
        for track, clip in self.placements:
            track.clips.append(clip)

    def undo(self, project: Project) -> None:
        for track, clip in self.placements:
            track.clips.remove(clip)
        for track in self.new_tracks:
            project.tracks.remove(track)


def add_files(project: Project, sources: list[Source], frame: int, row: int) -> AddClips:
    """One clip per file at ``frame``: the first on track ``row``, the next ones below it,
    creating tracks (named after the file) where none exist."""
    placements, new_tracks = [], []
    for i, source in enumerate(sources):
        if row + i < len(project.tracks):
            track = project.tracks[row + i]
        else:
            track = Track(Path(source.path).stem)
            new_tracks.append(track)
        placements.append((track, Clip(source.id, start=max(0, frame), length=source.frames)))
    return AddClips(placements, new_tracks)


@dataclass(eq=False)
class MoveClips:
    moves: list[tuple[Clip, Track, Track, int, int]]  # clip, from, to, old start, new start
    text: str = "Mover clipes"

    def redo(self, project: Project) -> None:
        self._indexes = []  # where each clip sat, so undo restores the exact order
        for clip, src, dst, _, new in self.moves:
            self._indexes.append(src.clips.index(clip))
            if src is not dst:
                src.clips.remove(clip)
                dst.clips.append(clip)
            clip.start = new

    def undo(self, project: Project) -> None:
        for (clip, src, dst, old, _), index in reversed(
            list(zip(self.moves, self._indexes, strict=True))
        ):
            if src is not dst:
                dst.clips.remove(clip)
                src.clips.insert(index, clip)
            clip.start = old


def move_clips(project: Project, clips: list[Clip], dframes: int, drows: int) -> MoveClips | None:
    """Shifts clips in time and across tracks, clamped to time 0 and the existing tracks."""
    rows = {}
    for clip in clips:
        track = project.track_of(clip)
        if track is not None:
            rows[clip] = project.tracks.index(track)
    if not rows:
        return None
    dframes = max(dframes, -min(c.start for c in rows))
    drows = min(max(drows, -min(rows.values())), len(project.tracks) - 1 - max(rows.values()))
    if dframes == 0 and drows == 0:
        return None
    return MoveClips(
        [
            (c, project.tracks[r], project.tracks[r + drows], c.start, c.start + dframes)
            for c, r in rows.items()
        ]
    )


@dataclass(eq=False)
class RemoveClips:
    removals: list[tuple[Track, Clip]]
    text: str = "Remover clipes"

    def redo(self, project: Project) -> None:
        self._indexes = [track.clips.index(clip) for track, clip in self.removals]
        for track, clip in self.removals:
            track.clips.remove(clip)

    def undo(self, project: Project) -> None:
        for (track, clip), index in reversed(list(zip(self.removals, self._indexes, strict=True))):
            track.clips.insert(index, clip)


PARAM_TEXT = {
    "name": "Nome",
    "volume_db": "Volume",
    "pan": "Pan",
    "mute": "Mute",
    "solo": "Solo",
    "bpm": "BPM",
    "beats_per_bar": "Compasso",
    "master_limiter": "Limitador do master",
    "path": "Localizar arquivo",
    "bypass": "Liga/desliga pedal",
    "markers": "Marcador",
}
MERGEABLE = {"volume_db", "pan", "bpm"}  # dragged controls: one drag = one undo step


@dataclass(eq=False)
class SetParam:
    """Sets one attribute of a track, a source or the project."""

    target: Track | Project | Source | FxSlot
    attr: str
    old: Any
    new: Any

    @property
    def text(self) -> str:
        label = PARAM_TEXT[self.attr]
        return f"{label} de {self.target.name}" if isinstance(self.target, Track) else label

    def redo(self, project: Project) -> None:
        setattr(self.target, self.attr, self.new)

    def undo(self, project: Project) -> None:
        setattr(self.target, self.attr, self.old)

    def try_merge(self, other: object) -> bool:
        if (
            isinstance(other, SetParam)
            and other.target is self.target
            and other.attr == self.attr
            and self.attr in MERGEABLE
        ):
            self.new = other.new
            return True
        return False


def set_param(target: Track | Project | Source | FxSlot, attr: str, value: Any) -> SetParam:
    return SetParam(target, attr, getattr(target, attr), value)


def add_marker(project: Project, frame: int) -> SetParam | None:
    """``None`` when there is already one there."""
    if frame in project.markers:
        return None
    return set_param(project, "markers", sorted([*project.markers, frame]))


def remove_marker(project: Project, frame: int) -> SetParam:
    return set_param(project, "markers", [m for m in project.markers if m != frame])


STEM_TRACKS = ("Voz", "Violão/Guitarra")


@dataclass(eq=False)
class AddTracksBelow:
    """Tracks made from one clip (its stems, its drums) right under its track; stems mute it
    (they replace it), drums don't (they play along)."""

    track: Track
    new_tracks: list[Track]
    was_muted: bool
    text: str = "Separar voz e instrumento"
    mute: bool = True

    def redo(self, project: Project) -> None:
        i = project.tracks.index(self.track) + 1
        project.tracks[i:i] = self.new_tracks
        self.track.mute = self.mute or self.was_muted

    def undo(self, project: Project) -> None:
        for track in self.new_tracks:
            project.tracks.remove(track)
        self.track.mute = self.was_muted


def add_stems(project: Project, clip: Clip, stems: list[Source]) -> AddTracksBelow | None:
    """One track per stem (``STEM_TRACKS`` order), each holding the same clip as ``clip``
    (same place, length, gain and fades) cut from the stem, which covers just that clip."""
    track = project.track_of(clip)
    if track is None:
        return None
    new_tracks = [
        Track(
            name,
            [Clip(s.id, clip.start, clip.length, 0, clip.gain, clip.fade_in, clip.fade_out)],
            volume_db=track.volume_db,
            pan=track.pan,
        )
        for name, s in zip(STEM_TRACKS, stems, strict=True)
    ]
    return AddTracksBelow(track, new_tracks, track.mute)


def add_drums(
    project: Project, clip: Clip, pieces: list[tuple[str, Source]]
) -> AddTracksBelow | None:
    """One track per drum piece, each with one clip over exactly ``clip``'s place (the piece's
    file covers just that clip). The guitar keeps playing."""
    track = project.track_of(clip)
    if track is None:
        return None
    new_tracks = [Track(name, [Clip(s.id, clip.start, clip.length)]) for name, s in pieces]
    return AddTracksBelow(track, new_tracks, track.mute, "Criar bateria", mute=False)


@dataclass(eq=False)
class SwapSources:
    """Clips moved to other sources of the same length (the drums made again)."""

    changes: list[tuple[Clip, str, str]]  # clip, old source id, new source id
    text: str

    def redo(self, project: Project) -> None:
        for clip, _, new in self.changes:
            clip.source_id = new

    def undo(self, project: Project) -> None:
        for clip, old, _ in self.changes:
            clip.source_id = old


def swap_sources(project: Project, ids: dict[str, str], text: str) -> SwapSources | None:
    changes = [
        (c, c.source_id, ids[c.source_id])
        for t in project.tracks
        for c in t.clips
        if c.source_id in ids
    ]
    return SwapSources(changes, text) if changes else None
