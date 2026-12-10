"""The timeline: ruler on top, track headers on the left, clip canvas, scrollbars.

Wheel: scrolls horizontally; Shift+wheel scrolls vertically; Ctrl+wheel zooms at the mouse.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QGridLayout, QScrollBar, QWidget

from dawvas.model.project import Project
from dawvas.ui.sources import SourcePool
from dawvas.ui.timeline.canvas import ClipCanvas
from dawvas.ui.timeline.headers import HeaderColumn
from dawvas.ui.timeline.ruler import Ruler
from dawvas.ui.timeline.view import HEADER_W, RULER_H, TRACK_H, TimelineView

ZOOM_STEP = 1.25
SCROLL_PX = 60  # per wheel notch
TAIL_SECONDS = 30  # empty room after the last clip
MIN_SECONDS = 60


class TimelineWidget(QWidget):
    files_dropped = Signal(list, int, int)
    edit = Signal(object)  # model command
    track_param = Signal(object, str, object)
    seek_requested = Signal(int)
    loop_dragged = Signal(int, int)
    track_clicked = Signal(object)

    def __init__(self, project: Project, pool: SourcePool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project = project
        self.view = TimelineView(project.rate)
        self.ruler = Ruler(project, self.view)
        self.headers = HeaderColumn(self.view)
        self.canvas = ClipCanvas(project, pool, self.view)
        self.hbar = QScrollBar(Qt.Orientation.Horizontal)
        self.vbar = QScrollBar(Qt.Orientation.Vertical)
        corner = QWidget()
        corner.setFixedSize(HEADER_W, RULER_H)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.addWidget(corner, 0, 0)
        grid.addWidget(self.ruler, 0, 1)
        grid.addWidget(self.headers, 1, 0)
        grid.addWidget(self.canvas, 1, 1)
        grid.addWidget(self.vbar, 1, 2)
        grid.addWidget(self.hbar, 2, 1)

        self.ruler.seek_requested.connect(self.seek_requested)
        self.ruler.loop_dragged.connect(self.loop_dragged)
        self.canvas.files_dropped.connect(self.files_dropped)
        self.canvas.edit.connect(self.edit)
        self.headers.param_changed.connect(self.track_param)
        self.headers.track_clicked.connect(self.track_clicked)
        self.canvas.track_clicked.connect(self.track_clicked)
        self.hbar.valueChanged.connect(self._on_hscroll)
        self.vbar.valueChanged.connect(self._on_vscroll)
        for widget in (self.ruler, self.headers, self.canvas):
            widget.installEventFilter(self)
        self.refresh()

    # --- state -> widgets ----------------------------------------------------------------------

    def refresh(self) -> None:
        """Call after any model change."""
        self.canvas.prune_selection()
        self.headers.set_tracks(self.project.tracks)
        self._update_scrollbars()
        self.repaint_all()

    def repaint_all(self) -> None:
        self.ruler.update()
        self.canvas.update()

    def set_position(self, frame: int, follow: bool = False) -> None:
        width = self.canvas.width()
        x = self.view.x_of(frame)
        if follow and (x > width * 0.95 or x < 0):
            self.view.left = max(0.0, frame - width * 0.05 * self.view.fpp)
            self._update_scrollbars()
            self.repaint_all()
        self.ruler.set_position(frame)
        self.canvas.set_position(frame)

    def _update_scrollbars(self) -> None:
        view, width = self.view, max(1, self.canvas.width())
        content = max(self.project.length + TAIL_SECONDS * view.rate, MIN_SECONDS * view.rate)
        total_px = int(content / view.fpp)
        self.hbar.blockSignals(True)
        self.hbar.setRange(0, max(0, total_px - width, int(view.left / view.fpp)))
        self.hbar.setPageStep(width)
        self.hbar.setSingleStep(SCROLL_PX)
        self.hbar.setValue(int(view.left / view.fpp))
        self.hbar.blockSignals(False)

        height = max(1, self.canvas.height())
        self.vbar.blockSignals(True)
        self.vbar.setRange(0, max(0, (len(self.project.tracks) + 1) * TRACK_H - height))
        self.vbar.setPageStep(height)
        self.vbar.setSingleStep(TRACK_H // 2)
        view.top = min(view.top, self.vbar.maximum())
        self.vbar.setValue(view.top)
        self.vbar.blockSignals(False)
        self.headers.relayout()

    def _on_hscroll(self, value: int) -> None:
        self.view.left = value * self.view.fpp
        self.repaint_all()

    def _on_vscroll(self, value: int) -> None:
        self.view.top = value
        self.headers.relayout()
        self.canvas.update()

    def resizeEvent(self, event: QEvent) -> None:
        super().resizeEvent(event)
        self._update_scrollbars()

    # --- wheel ---------------------------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            self.wheel(event, watched is self.headers)
            return True
        return super().eventFilter(watched, event)

    def wheel(self, event: QWheelEvent, over_headers: bool = False) -> None:
        delta = event.angleDelta()
        notches = (delta.y() or delta.x()) / 120
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            anchor = 0.0 if over_headers else event.position().x()
            self.view.zoom(ZOOM_STEP**notches, anchor)
            self._update_scrollbars()
            self.repaint_all()
        elif mods & Qt.KeyboardModifier.ShiftModifier or over_headers:
            self.vbar.setValue(self.vbar.value() - int(notches * SCROLL_PX))
        else:
            self.hbar.setValue(self.hbar.value() - int(notches * SCROLL_PX))
        event.accept()
