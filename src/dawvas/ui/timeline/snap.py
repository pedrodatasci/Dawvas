"""Snapping (``G``): to other clips' edges and the playhead when close, else to the grid."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable

from dawvas.model.project import Clip, Project
from dawvas.ui.timeline.ticks import grid_step
from dawvas.ui.timeline.view import TimelineView

SNAP_PX = 8  # how close (in pixels) an edge pulls


class Snapper:
    def __init__(self, edges: Iterable[int], grid: float | None, tolerance: float) -> None:
        self.edges = sorted(set(edges))
        self.grid = grid
        self.tolerance = tolerance

    @classmethod
    def off(cls) -> Snapper:
        return cls((), None, 0.0)

    @classmethod
    def for_view(
        cls, project: Project, view: TimelineView, playhead: int, moving: Iterable[Clip] = ()
    ) -> Snapper:
        """Edges of every clip except the ones being dragged, plus the playhead and zero."""
        if not view.snap:
            return cls.off()
        skip = set(moving)
        edges = [0, playhead]
        for track in project.tracks:
            for clip in track.clips:
                if clip not in skip and clip.length > 0:
                    edges += (clip.start, clip.end)
        grid = grid_step(view, project.bpm, project.beats_per_bar)
        return cls(edges, grid, SNAP_PX * view.fpp)

    def _edge_near(self, frame: float) -> int | None:
        i = bisect_left(self.edges, frame)
        near = [e for e in self.edges[max(0, i - 1) : i + 1] if abs(e - frame) <= self.tolerance]
        return min(near, key=lambda e: abs(e - frame)) if near else None

    def snap(self, frame: float) -> int:
        edge = self._edge_near(frame)
        if edge is not None:
            return edge
        if self.grid:
            return round(round(frame / self.grid) * self.grid)
        return round(frame)

    def snap_block(self, start: float, length: int) -> int:
        """New start for something ``length`` long being moved: either edge may stick to a
        clip edge; otherwise its start goes to the grid."""
        hits = [
            (abs(edge - frame), edge - frame)
            for frame in (start, start + length)
            if (edge := self._edge_near(frame)) is not None
        ]
        if hits:
            return round(start + min(hits)[1])
        return self.snap(start)
