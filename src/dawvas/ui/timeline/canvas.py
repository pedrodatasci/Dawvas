"""Clip area: lanes, clips with waveforms, selection, clip gestures and dropping files.

Gestures (see ``drag.py``): drag the body to move, the lower edges to trim, the top
squares for fades, Alt+drag vertically for clip gain. Right click opens ``clip_menu``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QContextMenuEvent,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QMenu, QWidget

from dawvas.model.commands import Command, MoveClips
from dawvas.model.edit import ClipState, EditClips, gain_to_db, state_of
from dawvas.model.project import Clip, Project, Track
from dawvas.ui.sources import SourcePool
from dawvas.ui.timeline.clip_paint import (
    CLIP_COLORS,
    DROP,
    ClipLook,
    draw_clip,
    draw_lane,
    grid_marks,
)
from dawvas.ui.timeline.drag import ClipDrag, Zone, zone_at
from dawvas.ui.timeline.snap import Snapper
from dawvas.ui.timeline.view import TRACK_H, TimelineView
from dawvas.ui.tosco import Paint, hand_font

LOADING_SECONDS = 4  # width of a clip whose length is not known yet
DRAG_THRESHOLD = 4
CURSORS = {
    Zone.BODY: Qt.CursorShape.ArrowCursor,
    Zone.TRIM_START: Qt.CursorShape.SizeHorCursor,
    Zone.TRIM_END: Qt.CursorShape.SizeHorCursor,
    Zone.FADE_IN: Qt.CursorShape.PointingHandCursor,
    Zone.FADE_OUT: Qt.CursorShape.PointingHandCursor,
    Zone.GAIN: Qt.CursorShape.SizeVerCursor,
}


class ClipCanvas(QWidget):
    files_dropped = Signal(list, int, int)  # paths, frame, first row
    edit = Signal(object)  # a model command, ready to push
    track_clicked = Signal(object)  # clicking a clip also selects its track

    def __init__(
        self, project: Project, pool: SourcePool, view: TimelineView, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.project, self.pool, self.view = project, pool, view
        self.selected: set[Clip] = set()
        self.position = 0
        self.clip_menu: QMenu | None = None  # set by the main window
        # a track's own audio for a source (a cleaned copy), else the pool's: set by the window
        self.waveform: Callable[[Track, str], tuple | None] | None = None
        self._drag: ClipDrag | None = None  # pressed on a clip
        self._snapper = Snapper.off()
        self._preview: Command | None = None  # what the drag would do, shown until release
        self._dragging = False
        self._band: QRectF | None = None
        self._band_base: set[Clip] = set()
        self._drop: tuple[float, int, int] | None = None  # frame, row, file count
        self.setAcceptDrops(True)
        self.setMouseTracking(True)  # cursor changes over edges and fade handles
        self.setFont(hand_font(9, bold=True))

    # --- geometry --------------------------------------------------------------------------------

    def _shown_length(self, length: int) -> int:
        return length if length > 0 else LOADING_SECONDS * self.project.rate

    def _rect(self, row: int, state: ClipState) -> QRect:
        x0 = round(self.view.x_of(state.start))
        x1 = round(self.view.x_of(state.start + self._shown_length(state.length)))
        return QRect(x0, self.view.row_y(row) + 3, max(x1 - x0, 3), TRACK_H - 6)

    def placed(self) -> list[tuple[Clip, int, ClipState]]:
        """(clip, row, state) as displayed, with the drag preview applied."""
        moved, edited = {}, {}
        if isinstance(self._preview, MoveClips):
            index = {id(t): i for i, t in enumerate(self.project.tracks)}
            moved = {m[0]: (index[id(m[2])], m[4]) for m in self._preview.moves}
        elif isinstance(self._preview, EditClips):
            edited = {c: new for c, _, new in self._preview.changes}
        out = []
        for row, track in enumerate(self.project.tracks):
            for clip in track.clips:
                state = edited.get(clip) or state_of(clip)
                if clip in moved:
                    row_, start = moved[clip]
                    out.append((clip, row_, state._replace(start=start)))
                else:
                    out.append((clip, row, state))
        return out

    def hit(self, pos: QPointF) -> tuple[Clip, int, Zone] | None:
        for clip, row, state in reversed(self.placed()):
            rect = self._rect(row, state)
            if rect.contains(pos.toPoint()):
                return clip, row, zone_at(rect, clip, self.view.fpp, pos.toPoint())
        return None

    def clip_at(self, pos: QPointF) -> Clip | None:
        hit = self.hit(pos)
        return hit[0] if hit else None

    # --- painting --------------------------------------------------------------------------------

    def set_position(self, frame: int) -> None:
        if frame != self.position:
            for f in (self.position, frame):
                self.update(QRect(int(self.view.x_of(f)) - 2, 0, 5, self.height()))
            self.position = frame

    def _look(self, clip: Clip, state: ClipState, track: Track | None = None) -> ClipLook:
        source = self.project.sources[clip.source_id]
        selected = clip in self.selected
        if clip.source_id in self.pool.missing:
            return ClipLook(f"{source.name} — arquivo não encontrado", Paint.RED, Paint.WHITE)
        if clip.source_id in self.pool.errors:
            return ClipLook(f"{source.name} — erro ao abrir", Paint.RED, Paint.WHITE)
        progress = self.pool.loading_progress(clip.source_id)
        if progress is not None or clip.source_id not in self.pool.arrays:
            label = f"{source.name} — carregando... {progress or 0:.0%}"
            return ClipLook(label, Paint.YELLOW if selected else Paint.WHITE, Paint.BLACK)
        label = clip.name or source.name
        if state.gain != 1.0:
            label += f"  ({gain_to_db(state.gain):+.1f} dB)"
        fpp = self.view.fpp
        own = self.waveform(track, clip.source_id) if self.waveform and track else None
        data, peaks = own or (self.pool.arrays[clip.source_id], self.pool.peaks[clip.source_id])
        return ClipLook(
            label,
            Paint.YELLOW if selected else CLIP_COLORS.get(clip.color, CLIP_COLORS[""])[1],
            Paint.BLACK,
            data,
            peaks,
            state.source_offset,
            fpp,
            state.gain,
            state.fade_in / fpp,
            state.fade_out / fpp,
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        dirty, bounds, view = event.rect(), self.rect(), self.view
        p.fillRect(dirty, Paint.WHITE)
        tracks = self.project.tracks
        first, last = max(0, view.row_at(dirty.top())), view.row_at(dirty.bottom())
        for row in range(first, min(last, len(tracks) - 1) + 1):
            draw_lane(p, QRect(dirty.left(), view.row_y(row), dirty.width(), TRACK_H), row)
        for x, color in grid_marks(view, self.project, self.width()):
            if dirty.left() - 1 <= x <= dirty.right() + 1:
                p.fillRect(int(x), dirty.top(), 1, dirty.height(), color)

        if self._drop is not None:
            _, row, count = self._drop
            top = view.row_y(row)
            p.fillRect(QRect(0, top, self.width(), count * TRACK_H).intersected(dirty), DROP)

        f0, f1 = view.frame_at(dirty.left() - 2), view.frame_at(dirty.right() + 2)
        for clip, row, state in self.placed():
            length = self._shown_length(state.length)
            if first <= row <= last and state.start <= f1 and state.start + length >= f0:
                draw_clip(
                    p, self._rect(row, state), dirty, bounds, self._look(clip, state, tracks[row])
                )

        if not tracks:
            p.setPen(Paint.GRAY)
            p.setFont(hand_font(14))
            p.drawText(
                bounds, Qt.AlignmentFlag.AlignCenter, "Arraste arquivos de áudio ou vídeo para cá"
            )
        if self._band is not None:
            p.setPen(QPen(Paint.BLACK, 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self._band.normalized())
        if self._drop is not None:
            p.setPen(QPen(Paint.RED, 2, Qt.PenStyle.DashLine))
            x = int(view.x_of(self._drop[0]))
            p.drawLine(x, 0, x, self.height())
        p.fillRect(int(view.x_of(self.position)), dirty.top(), 2, dirty.height(), Paint.RED)

    # --- selection and clip gestures --------------------------------------------------------

    def prune_selection(self) -> None:
        alive = {c for t in self.project.tracks for c in t.clips}
        self.selected &= alive

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos, mods = event.position(), event.modifiers()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        hit = self.hit(pos)
        if hit is not None:
            clip, row, zone = hit
            self.track_clicked.emit(self.project.tracks[row])
            if shift:
                self.selected ^= {clip}
            elif clip not in self.selected or zone is not Zone.BODY:
                self.selected = {clip}
            if zone is Zone.BODY and mods & Qt.KeyboardModifier.AltModifier:
                zone = Zone.GAIN
            if clip in self.selected:
                clips = list(self.selected)
                self._drag = ClipDrag(zone, clip, clips, pos.x(), pos.y(), row)
                moving = clips if zone is Zone.BODY else [clip]
                self._snapper = Snapper.for_view(self.project, self.view, self.position, moving)
        else:
            self._band_base = set(self.selected) if shift else set()
            self.selected = set(self._band_base)
            self._band = QRectF(pos, pos)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._drag is not None:
            press = QPointF(self._drag.x0, self._drag.y0)
            if not self._dragging and (pos - press).manhattanLength() < DRAG_THRESHOLD:
                return
            self._dragging = True
            self._preview = self._drag.preview(
                self.project, self.view, self._snapper, pos.x(), pos.y()
            )
            self.update()
        elif self._band is not None:
            self._band.setBottomRight(pos)
            band = self._band.normalized().toRect()
            hits = {c for c, row, s in self.placed() if self._rect(row, s).intersects(band)}
            self.selected = self._band_base | hits
            self.update()
        elif not event.buttons():
            hit = self.hit(pos)
            zone = hit[2] if hit else Zone.BODY
            if zone is Zone.BODY and event.modifiers() & Qt.KeyboardModifier.AltModifier:
                zone = Zone.GAIN if hit else Zone.BODY
            self.setCursor(CURSORS[zone])

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and self._preview is not None:
            self.edit.emit(self._preview)
        self._drag, self._preview, self._dragging, self._band = None, None, False, None
        self.update()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        clip = self.clip_at(QPointF(event.pos()))
        if clip is not None and clip not in self.selected:
            self.selected = {clip}
            self.update()
        if self.clip_menu is not None:
            self.clip_menu.exec(event.globalPos())

    # --- dropping files ---------------------------------------------------------------------

    @staticmethod
    def _paths(event: QDropEvent) -> list[str]:
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        return [
            u.toLocalFile() for u in urls if u.isLocalFile() and Path(u.toLocalFile()).is_file()
        ]

    @staticmethod
    def _accept_copy(event: QDropEvent) -> None:
        # Always "copy": if Explorer were told we moved the file, it could delete the original.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def _drop_target(self, pos: QPointF) -> tuple[float, int]:
        row = min(max(self.view.row_at(pos.y()), 0), len(self.project.tracks))
        return max(0.0, self.view.frame_at(pos.x())), row

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._paths(event):
            self._accept_copy(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        count = len(self._paths(event))
        if count:
            self._drop = (*self._drop_target(event.position()), count)
            self._accept_copy(event)
            self.update()

    def dragLeaveEvent(self, event: object) -> None:
        self._drop = None
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = self._paths(event)
        frame, row = self._drop_target(event.position())
        self._drop = None
        self.update()
        if paths:
            self._accept_copy(event)
            self.files_dropped.emit(paths, int(frame), row)
