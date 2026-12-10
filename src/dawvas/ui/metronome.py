"""Metronome toggle and volume: a preference of the app, not part of the project (no undo)."""

from __future__ import annotations

from PySide6.QtCore import QObject, QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox, QWidget

from dawvas.audio.engine import AudioEngine
from dawvas.audio.metronome import DEFAULT_DB, VOLUME_RANGE, Click
from dawvas.model.project import Project
from dawvas.ui import shortcuts


def settings() -> QSettings:
    return QSettings("Dawvas", "Dawvas")


class Metronome(QObject):
    """Rebuilds the click whenever the tempo, the meter or the volume change."""

    def __init__(self, parent: QWidget, engine: AudioEngine) -> None:
        super().__init__(parent)
        self.engine = engine
        self._project: Project | None = None
        s = settings()
        self.action = QAction("&Metrônomo", parent)
        self.action.setIconText("Metrônomo (K)")
        self.action.setCheckable(True)
        self.action.setShortcut(shortcuts.METRONOME)
        self.action.setChecked(s.value("metronome/on", False, type=bool))
        self.action.toggled.connect(self._toggled)
        self.volume = QSpinBox()
        self.volume.setRange(int(VOLUME_RANGE[0]), int(VOLUME_RANGE[1]))
        self.volume.setValue(int(s.value("metronome/volume_db", DEFAULT_DB, type=float)))
        self.volume.setSuffix(" dB")
        self.volume.setToolTip("Volume do metrônomo")
        self.volume.setKeyboardTracking(False)
        self.volume.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.volume.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.volume.editingFinished.connect(self.volume.clearFocus)  # Space back to transport
        self.volume.valueChanged.connect(self._volume_changed)

    def sync(self, project: Project) -> None:
        """After every project change (the tempo or the meter may have changed)."""
        self._project = project
        self._apply()

    def _toggled(self, on: bool) -> None:
        settings().setValue("metronome/on", on)
        self._apply()

    def _volume_changed(self, value: int) -> None:
        settings().setValue("metronome/volume_db", float(value))
        self._apply()

    def _apply(self) -> None:
        p = self._project
        if p is None or not self.action.isChecked():
            self.engine.set_click(None)
            return
        self.engine.set_click(
            Click.make(p.rate, p.bpm, p.beats_per_bar, float(self.volume.value()))
        )
