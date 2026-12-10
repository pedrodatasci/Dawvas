"""Freeze / unfreeze a track: its clips through its pedals, rendered once to a file, play as
one clip with no pedals (no CPU); the real clips and pedals wait in ``track.frozen``.

The render is pre-fader (the pedals sit before the fader), so volume, pan, mute and solo
still work on a frozen track and it sounds the same as before.
"""

from __future__ import annotations

from dataclasses import dataclass

from dawvas.model.project import Clip, Frozen, Project, Source, Track


@dataclass(eq=False)
class FreezeTrack:
    track: Track
    rendered: Clip
    text: str = "Congelar track"

    def redo(self, project: Project) -> None:
        self.track.frozen = Frozen(self.track.clips, self.track.fx)
        self.track.clips, self.track.fx = [self.rendered], []

    def undo(self, project: Project) -> None:
        stash = self.track.frozen
        assert stash is not None
        self.track.clips, self.track.fx, self.track.frozen = stash.clips, stash.fx, None


@dataclass(eq=False)
class UnfreezeTrack:
    track: Track
    stash: Frozen
    rendered: list[Clip]
    text: str = "Descongelar track"

    def redo(self, project: Project) -> None:
        self.track.clips, self.track.fx = self.stash.clips, self.stash.fx
        self.track.frozen = None

    def undo(self, project: Project) -> None:
        self.track.frozen = self.stash
        self.track.clips, self.track.fx = self.rendered, []


def freeze(project: Project, track: Track, source: Source, start: int) -> FreezeTrack | None:
    """``source`` holds the track rendered from frame ``start`` of the timeline."""
    if track not in project.tracks or track.frozen is not None or not source.frames:
        return None
    return FreezeTrack(track, Clip(source.id, start, source.frames))


def unfreeze(project: Project, track: Track) -> UnfreezeTrack | None:
    if track not in project.tracks or track.frozen is None:
        return None
    return UnfreezeTrack(track, track.frozen, track.clips)


def span(track: Track) -> tuple[int, int] | None:
    """[first clip start, last clip end) of a track's clips, None if it has none."""
    clips = [c for c in track.clips if c.length > 0]
    if not clips:
        return None
    return min(c.start for c in clips), max(c.end for c in clips)
