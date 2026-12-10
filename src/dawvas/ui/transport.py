"""Transport bar: play/stop, start, clock, master meter and limiter, loop/snap, BPM, meter."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QWidget,
)

from dawvas.ui.meters import MeterBar
from dawvas.ui.tosco import hand_font

BPM_RANGE = (20.0, 300.0)


def format_time(frames: int, rate: int) -> str:
    seconds = frames / rate
    return f"{int(seconds // 60):02d}:{seconds % 60:04.1f}"


class TransportBar(QWidget):
    """Buttons never take focus, so Space always reaches the global shortcut."""

    bpm_changed = Signal(float)
    meter_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.play_button = QPushButton("▶ Tocar")
        self.home_button = QPushButton("⏮ Início")
        for button in (self.play_button, self.home_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setMinimumWidth(96)
        self.clock = QLabel()
        self.clock.setFont(hand_font(16, bold=True))
        self.clock.setMinimumWidth(220)
        self.master = MeterBar()
        self.master.setToolTip("Pico do master")
        self.limiter_button = QToolButton()
        self.loop_button, self.snap_button = QToolButton(), QToolButton()
        for button in (self.limiter_button, self.loop_button, self.snap_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setMinimumWidth(80)

        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(*BPM_RANGE)
        self.bpm.setDecimals(1)
        self.bpm.setSuffix(" BPM")
        self.meter = QSpinBox()
        self.meter.setRange(1, 12)
        self.meter.setSuffix("/4")
        self.meter.setToolTip("Tempos por compasso")
        for box in (self.bpm, self.meter):
            box.setKeyboardTracking(False)  # one change on Enter, not one per digit
            box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
            box.editingFinished.connect(box.clearFocus)  # give Space back to the transport
        self.bpm.valueChanged.connect(self.bpm_changed)
        self.meter.valueChanged.connect(self.meter_changed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(self.play_button)
        layout.addWidget(self.home_button)
        layout.addSpacing(16)
        layout.addWidget(self.clock)
        layout.addWidget(QLabel("Master"))
        layout.addWidget(self.master)
        layout.addWidget(self.limiter_button)
        layout.addStretch()
        for widget in (self.loop_button, self.snap_button, self.bpm, self.meter):
            layout.addWidget(widget)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_toggles(self, limiter: QAction, loop: QAction, snap: QAction) -> None:
        self.limiter_button.setDefaultAction(limiter)
        self.loop_button.setDefaultAction(loop)
        self.snap_button.setDefaultAction(snap)

    def add_metronome(self, action: QAction, volume: QWidget) -> None:
        button = QToolButton()
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setDefaultAction(action)
        layout = self.layout()
        at = layout.indexOf(self.bpm)
        layout.insertWidget(at, volume)
        layout.insertWidget(at, button)

    def show_state(self, playing: bool, clock: str) -> None:
        text = "■ Parar" if playing else "▶ Tocar"
        if self.play_button.text() != text:
            self.play_button.setText(text)
        if self.clock.text() != clock:
            self.clock.setText(clock)

    def show_project(self, bpm: float, beats_per_bar: int) -> None:
        """Shows the project's values without emitting changes (e.g. after an undo)."""
        for box, value in ((self.bpm, bpm), (self.meter, beats_per_bar)):
            if box.value() != value:
                box.blockSignals(True)
                box.setValue(value)
                box.blockSignals(False)
