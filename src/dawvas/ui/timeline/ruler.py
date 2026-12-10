"""Ruler: bars on top, time below. Click or drag the bottom half to move the playhead;
drag the top half to set the loop region (a plain click there also moves the playhead).
Markers are blue flags: a click goes to one, the right button removes it."""

from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent, QPolygonF
from PySide6.QtWidgets import QMenu, QWidget

from dawvas.model.project import Project
from dawvas.ui.timeline.snap import Snapper
from dawvas.ui.timeline.ticks import bar_ticks, time_ticks
from dawvas.ui.timeline.view import RULER_H, TimelineView
from dawvas.ui.tosco import Paint, hand_font, ink

DRAG_THRESHOLD = 4
MIN_LOOP_PX = 4
MARKER_GRAB = 7  # px either side of a marker


class Ruler(QWidget):
    seek_requested = Signal(int)
    loop_dragged = Signal(int, int)  # start, end frames
    marker_removed = Signal(int)  # frame

    def __init__(self, project: Project, view: TimelineView, parent: QWidget | None = None):
        super().__init__(parent)
        self.project, self.view = project, view
        self.position = 0
        self.setFixedHeight(RULER_H)
        self._font = hand_font(9)
        self._small = hand_font(8, bold=True)
        self._loop_press: float | None = None  # x where a press in the top half started
        self._looping = False
        self._snapper = Snapper.off()
        self._on_marker = False  # pressed on a marker: no drag

    def set_position(self, frame: int) -> None:
        if frame != self.position:
            for f in (self.position, frame):
                x = int(self.view.x_of(f))
                self.update(QRect(x - 8, 0, 17, self.height()))
            self.position = frame

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.fillRect(event.rect(), Paint.WHITE)
        p.setFont(self._font)
        h, w = self.height(), self.width()
        loop = self.view.loop
        if loop is not None:
            x0, x1 = self.view.x_of(loop[0]), self.view.x_of(loop[1])
            band = QRectF(x0, 1, x1 - x0, h / 2 - 2)
            p.fillRect(band, Paint.YELLOW if self.view.loop_on else Paint.SILVER)
            p.setPen(ink(2))
            p.drawLine(QLineF(x0, 1, x0, h / 2 - 1))
            p.drawLine(QLineF(x1, 1, x1, h / 2 - 1))
        p.setPen(ink(1))
        for x, bar in bar_ticks(self.view, w, self.project.bpm, self.project.beats_per_bar):
            p.drawLine(QLineF(x, 0, x, h / 2 - 2))
            p.drawText(QPointF(x + 3, 12), str(bar))
        for x, label in time_ticks(self.view, w):
            p.drawLine(QLineF(x, h - 12, x, h))
            p.drawText(QRectF(x + 3, h - 17, 80, 16), Qt.AlignmentFlag.AlignLeft, label)
        p.setPen(ink(2))
        p.drawLine(0, h - 1, w, h - 1)
        self._paint_markers(p, w, h)

        x = self.view.x_of(self.position)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(Paint.RED)
        p.drawPolygon(QPolygonF([QPointF(x - 7, h - 12), QPointF(x + 7, h - 12), QPointF(x, h)]))

    def _paint_markers(self, p: QPainter, w: int, h: int) -> None:
        for i, frame in enumerate(self.project.markers, 1):
            x = self.view.x_of(frame)
            if not -30 < x < w + 2:
                continue
            p.setPen(ink(2, Paint.BLUE))
            p.drawLine(QLineF(x, 0, x, h - 1))
            flag = QRectF(x, 0, 14, 11)
            p.fillRect(flag, Paint.BLUE)
            p.setPen(ink(1, Paint.WHITE))
            p.setFont(self._small)
            p.drawText(flag, Qt.AlignmentFlag.AlignCenter, str(i))

    def marker_at(self, x: float) -> int | None:
        near = [m for m in self.project.markers if abs(self.view.x_of(m) - x) <= MARKER_GRAB]
        return min(near, key=lambda m: abs(self.view.x_of(m) - x), default=None)

    def _seek_to(self, event: QMouseEvent) -> None:
        self.seek_requested.emit(int(max(0.0, self.view.frame_at(event.position().x()))))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        marker = self.marker_at(event.position().x())
        if marker is not None and event.button() == Qt.MouseButton.RightButton:
            menu = QMenu(self)
            n = self.project.markers.index(marker) + 1
            menu.addAction(f"Remover marcador {n}", lambda: self.marker_removed.emit(marker))
            menu.exec(event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if marker is not None:
            self._on_marker = True
            self.seek_requested.emit(marker)
            return
        if event.position().y() < self.height() / 2:
            self._loop_press, self._looping = event.position().x(), False
            self._snapper = Snapper.for_view(self.project, self.view, self.position)
        else:
            self._seek_to(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not event.buttons() & Qt.MouseButton.LeftButton or self._on_marker:
            return
        x = event.position().x()
        if self._loop_press is None:
            self._seek_to(event)
            return
        if not self._looping and abs(x - self._loop_press) < DRAG_THRESHOLD:
            return
        self._looping = True
        a, b = sorted(
            self._snapper.snap(max(0.0, self.view.frame_at(v))) for v in (self._loop_press, x)
        )
        if (b - a) / self.view.fpp >= MIN_LOOP_PX:
            self.loop_dragged.emit(a, b)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._loop_press is not None and not self._looping:
            self._seek_to(event)  # a plain click on the top half
        self._loop_press, self._looping, self._on_marker = None, False, False
