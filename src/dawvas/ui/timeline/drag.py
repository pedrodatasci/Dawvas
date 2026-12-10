"""Mouse gestures on clips: which part was grabbed, and the command each drag would make.

A drag only builds a command; the canvas shows it as a preview and emits it on release.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from PySide6.QtCore import QPoint, QRect

from dawvas.model.commands import Command, move_clips
from dawvas.model.edit import (
    edit_clips,
    gain_db,
    set_fade_in,
    set_fade_out,
    trim_end,
    trim_start,
    with_gain_db,
)
from dawvas.model.project import Clip, Project
from dawvas.ui.timeline.clip_paint import LABEL_H, fade_handles
from dawvas.ui.timeline.snap import Snapper
from dawvas.ui.timeline.view import TimelineView

EDGE_PX = 6  # grab width of the trim edges
GAIN_DB_PER_PX = 0.1  # Alt+drag: 100 px = 10 dB


class Zone(Enum):
    BODY = auto()
    TRIM_START = auto()
    TRIM_END = auto()
    FADE_IN = auto()
    FADE_OUT = auto()
    GAIN = auto()  # Alt+drag on the body


def zone_at(rect: QRect, clip: Clip, fpp: float, pos: QPoint) -> Zone:
    if clip.length == 0:  # still loading: can only be moved
        return Zone.BODY
    handles = fade_handles(rect, clip.fade_in / fpp, clip.fade_out / fpp)
    if handles is not None:
        fade_in, fade_out = (h.adjusted(-3, -3, 3, 3) for h in handles)
        # When both handles meet, grab the one on the side the mouse is on.
        if fade_in.contains(pos) and (not fade_out.contains(pos) or pos.x() < rect.center().x()):
            return Zone.FADE_IN
        if fade_out.contains(pos):
            return Zone.FADE_OUT
    if pos.y() >= rect.top() + LABEL_H:
        edge = min(EDGE_PX, rect.width() // 3)
        if pos.x() < rect.left() + edge:
            return Zone.TRIM_START
        if pos.x() > rect.right() - edge:
            return Zone.TRIM_END
    return Zone.BODY


@dataclass
class ClipDrag:
    zone: Zone
    clip: Clip  # the one under the mouse
    clips: list[Clip]  # the selection (moved or re-gained together)
    x0: float
    y0: float
    row0: int

    def preview(
        self, project: Project, view: TimelineView, snapper: Snapper, x: float, y: float
    ) -> Command | None:
        clip, zone = self.clip, self.zone
        dframes = (x - self.x0) * view.fpp
        if zone is Zone.BODY:
            start = snapper.snap_block(clip.start + dframes, clip.length)
            drows = view.row_at(y) - self.row0
            return move_clips(project, self.clips, start - clip.start, drows)
        if zone is Zone.GAIN:
            delta = (self.y0 - y) * GAIN_DB_PER_PX
            changes = [(c, with_gain_db(c, gain_db(c) + delta)) for c in self.clips]
            return edit_clips(changes, "Ganho do clipe")
        if zone is Zone.TRIM_START:
            new = trim_start(clip, snapper.snap(clip.start + dframes))
            return edit_clips([(clip, new)], "Aparar clipe")
        if zone is Zone.TRIM_END:
            source_frames = project.sources[clip.source_id].frames
            new = trim_end(clip, snapper.snap(clip.end + dframes), source_frames)
            return edit_clips([(clip, new)], "Aparar clipe")
        if zone is Zone.FADE_IN:
            return edit_clips([(clip, set_fade_in(clip, round(clip.fade_in + dframes)))], "Fade in")
        new = set_fade_out(clip, round(clip.fade_out - dframes))
        return edit_clips([(clip, new)], "Fade out")
