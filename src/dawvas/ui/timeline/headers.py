"""Track headers: name, Mute/Solo, volume fader, pan knob and a peak meter."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from dawvas.audio.snapshot import MAX_DB, MIN_DB
from dawvas.model.project import Track
from dawvas.ui.meters import Falloff, draw_meter
from dawvas.ui.pedals.knob import Knob
from dawvas.ui.timeline.view import HEADER_W, TRACK_H, TimelineView
from dawvas.ui.tosco import Paint, hand_font

BUTTON_CSS = (
    "QPushButton {{ border: 2px solid black; background: white; font-weight: bold; }}"
    "QPushButton:checked {{ background: {}; color: {}; }}"
)


def _db_text(db: float) -> str:
    return "-∞ dB" if db <= MIN_DB else f"{db:+.1f} dB"


class TrackHeader(QWidget):
    param_changed = Signal(object, str, object)  # track, attribute, value
    clicked = Signal(object)  # track

    def __init__(self, track: Track, index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.track = track
        self.selected = False  # its pedals are in the rack; M/S keys act on it
        self.level = Falloff()
        self.setFixedSize(HEADER_W, TRACK_H)

        self.name = QLabel()
        self.name.setFont(hand_font(11, bold=True))
        self.mute = self._toggle("M", "#ff0000", "white", "mute")
        self.solo = self._toggle("S", "#ffff00", "black", "solo")

        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(int(MIN_DB * 10), int(MAX_DB * 10))
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.valueChanged.connect(
            lambda v: self.param_changed.emit(self.track, "volume_db", v / 10)
        )
        self.db_label = QLabel()
        self.db_label.setFixedWidth(52)
        self.pan = Knob(-1.0, 1.0, 0.0, size=28, seed=500 + index)
        self.pan.valueChanged.connect(lambda v: self.param_changed.emit(self.track, "pan", v))

        top = QHBoxLayout()
        top.addWidget(self.name, 1)
        top.addWidget(self.mute)
        top.addWidget(self.solo)
        bottom = QHBoxLayout()
        bottom.addWidget(self.volume, 1)
        bottom.addWidget(self.db_label)
        bottom.addWidget(self.pan)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 9)  # room for the meter at the bottom
        layout.addLayout(top)
        layout.addLayout(bottom)
        self.sync()

    def _toggle(self, text: str, color: str, fg: str, attr: str) -> QPushButton:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setFixedSize(26, 24)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setStyleSheet(BUTTON_CSS.format(color, fg))
        button.toggled.connect(lambda on: self.param_changed.emit(self.track, attr, on))
        return button

    def sync(self) -> None:
        """Shows the model's values without emitting changes."""
        t = self.track
        for widget in (self.mute, self.solo, self.volume, self.pan):
            widget.blockSignals(True)
        self.name.setText(t.name)
        self.name.setToolTip(t.name)
        self.mute.setChecked(t.mute)
        self.solo.setChecked(t.solo)
        self.volume.setValue(round(t.volume_db * 10))
        self.pan.setValue(t.pan)
        for widget in (self.mute, self.solo, self.volume, self.pan):
            widget.blockSignals(False)
        self.db_label.setText(_db_text(t.volume_db))
        self.pan.setToolTip(f"Pan: {t.pan:+.2f}")

    def _meter_rect(self) -> QRect:
        return QRect(8, self.height() - 9, self.width() - 18, 5)

    def feed_meter(self, peak: float, dt: float) -> None:
        if self.level.feed(peak, dt):
            self.update(self._meter_rect())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.clicked.emit(self.track)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), Paint.YELLOW if self.selected else Paint.SILVER)
        p.fillRect(0, self.height() - 2, self.width(), 2, Paint.BLACK)
        p.fillRect(self.width() - 2, 0, 2, self.height(), Paint.BLACK)
        draw_meter(p, self._meter_rect(), self.level.db)


class HeaderColumn(QWidget):
    param_changed = Signal(object, str, object)
    track_clicked = Signal(object)

    def __init__(self, view: TimelineView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self.headers: list[TrackHeader] = []
        self.selected: Track | None = None
        self.setFixedWidth(HEADER_W)

    def set_selected(self, track: Track | None) -> None:
        self.selected = track
        for header in self.headers:
            if header.selected != (header.track is track):
                header.selected = header.track is track
                header.update()

    def set_tracks(self, tracks: list[Track]) -> None:
        if [h.track for h in self.headers] != tracks:
            for header in self.headers:
                header.deleteLater()
            self.headers = []
            for i, track in enumerate(tracks):
                header = TrackHeader(track, i, self)
                header.param_changed.connect(self.param_changed)
                header.clicked.connect(self.track_clicked)
                header.selected = track is self.selected
                header.show()
                self.headers.append(header)
        for header in self.headers:
            header.sync()
        self.relayout()

    def relayout(self) -> None:
        for i, header in enumerate(self.headers):
            header.move(0, self.view.row_y(i))

    def paintEvent(self, event: QPaintEvent) -> None:
        QPainter(self).fillRect(event.rect(), Paint.WHITE)
