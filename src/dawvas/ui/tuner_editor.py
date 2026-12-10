"""The AFINADOR's editor window: the track's singing on a piano roll, the key, the scale
and the knobs, every note visible and movable by hand (like ReaTune's manual mode).

Opens when the tuner is added, and with a double click on the pedal. The analysis (pitch and
notes of what the tuner hears: the cleaned voice when LIMPA VOZ comes first) runs in the
background; every change is a model command, so it undoes, saves and re-renders as usual.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from dawvas.clean.tuner import SCALES, VoiceTuner
from dawvas.fx.params import NOTE_NAMES
from dawvas.model.pedals import TURN, set_pedal_params
from dawvas.model.project import FxSlot, Track
from dawvas.ui.tuner_view import Part, PitchView

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow

HINT = "Arraste uma nota para escolher a nota · 2 cliques: não corrigir · botão direito: automático"


class _Signals(QObject):
    done = Signal(str, object, object)  # source id, token, (f0, notes)


class _Analyse(QRunnable):
    def __init__(self, source_id: str, token: object, audio: np.ndarray, rate: int) -> None:
        super().__init__()
        self.source_id, self.token, self.audio, self.rate = source_id, token, audio, rate
        self.signals = _Signals()

    def run(self) -> None:
        self.signals.done.emit(
            self.source_id, self.token, VoiceTuner.analyse(self.audio, self.rate)
        )


class TunerEditor(QWidget):
    closed = Signal(object)  # the slot

    def __init__(self, window: MainWindow, track: Track, slot: FxSlot) -> None:
        super().__init__(window, Qt.WindowType.Window)
        self.window_, self.track, self.slot = window, track, slot
        self.rate = window.engine.rate
        self._analyses: dict[str, tuple[object, tuple]] = {}  # source -> (token, (f0, notes))
        self._running: set[str] = set()
        self._threads = QThreadPool(self)
        self._threads.setMaxThreadCount(1)
        self.setWindowTitle(f"Afinador — {track.name}")
        self.resize(1000, 480)

        self.key = QComboBox()
        self.key.addItems(list(NOTE_NAMES))
        self.scale = QComboBox()
        self.scale.addItems(list(SCALES))
        self.amount = _slider(0, 100)
        self.tolerance = _slider(0, 50)
        self.amount_label, self.tolerance_label = QLabel(), QLabel()
        self.detect = QPushButton("Detectar tom")
        self.status = QLabel()
        self.view = PitchView()
        top = QHBoxLayout()
        for label, widget in (("Tom", self.key), ("Escala", self.scale)):
            top.addWidget(QLabel(label))
            top.addWidget(widget)
        for label, slider, value in (
            ("Correção", self.amount, self.amount_label),
            ("Tolerância", self.tolerance, self.tolerance_label),
        ):
            top.addWidget(QLabel(label))
            top.addWidget(slider)
            top.addWidget(value)
        top.addWidget(self.detect)
        top.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.status)

        self.key.currentIndexChanged.connect(lambda i: self._set({"key": float(i)}))
        self.scale.currentIndexChanged.connect(lambda i: self._set({"scale": float(i)}))
        self.amount.valueChanged.connect(lambda v: self._set({"amount": v / 100}))
        self.tolerance.valueChanged.connect(lambda v: self._set({"tolerance": float(v)}))
        self.detect.clicked.connect(lambda: window.keys.detect(track, slot))
        self.view.changed.connect(self._set)
        self.view.seek.connect(lambda s: window.seek(round(s * self.rate)))
        self._links = [
            (window.undo_stack.indexChanged, self.sync),
            (window.cleaner.ready, self.sync),
            (window.cleaner.progress, self._show_status),
        ]
        for signal, receiver in self._links:
            signal.connect(receiver)
        self._timer = QTimer(self, interval=33)
        self._timer.timeout.connect(self._follow_playhead)
        self._timer.start()

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self._threads.waitForDone(30_000)
        for signal, receiver in self._links:
            signal.disconnect(receiver)
        self._links = []
        super().closeEvent(event)
        self.closed.emit(self.slot)
        self.deleteLater()

    # --- model -> editor ----------------------------------------------------------------------

    def sync(self) -> None:
        if not self.isVisible():
            return
        project = self.window_.project
        if self.track not in project.tracks or self.slot not in self.track.fx:
            self.close()
            return
        params = self.slot.params
        for widget, value in (
            (self.key, round(params.get("key", 0.0)) % 12),
            (self.scale, int(params.get("scale", 0.0)) % len(SCALES)),
            (self.amount, round(params.get("amount", 1.0) * 100)),
            (self.tolerance, round(params.get("tolerance", 10.0))),
        ):
            widget.blockSignals(True)
            (widget.setCurrentIndex if isinstance(widget, QComboBox) else widget.setValue)(value)
            widget.blockSignals(False)
        self.amount_label.setText(f"{self.amount.value()}%")
        self.tolerance_label.setText(f"{self.tolerance.value()} cents")
        self._analyse_missing()
        self.view.set_parts(self._parts(), self._scale_notes(), params.get("ref", 0.0) / 100)
        self._show_status()

    def _scale_notes(self) -> list[int]:
        key = round(self.slot.params.get("key", 0.0))
        return [(key + s) % 12 for s in SCALES[tuple(SCALES)[self.scale.currentIndex()]]]

    def _parts(self) -> list[Part]:
        parts = []
        for clip in self.track.clips:
            found = self._analyses.get(clip.source_id)
            if found is None:
                continue
            f0, notes = found[1]
            plan = VoiceTuner.plan(
                f0, notes, VoiceTuner.for_source(self.slot.params, clip.source_id)
            )
            start = clip.start / self.rate
            parts.append(Part(clip.source_id, (clip.start - clip.source_offset) / self.rate,
                              (start, start + clip.length / self.rate), plan))  # fmt: skip
        return parts

    def _analyse_missing(self) -> None:
        for sid in {c.source_id for c in self.track.clips}:
            audio = self.window_.cleaner.stage_input(self.slot, sid)
            if audio is None or sid in self._running:
                continue
            token = getattr(audio, "filename", None) or id(audio)
            if self._analyses.get(sid, (None,))[0] == token:
                continue
            self._running.add(sid)
            job = _Analyse(sid, token, audio, self.rate)
            job.signals.done.connect(self._analysed)
            self._threads.start(job)

    def _analysed(self, source_id: str, token: object, result: tuple) -> None:
        self._running.discard(source_id)
        self._analyses[source_id] = (token, result)
        self.sync()

    def _show_status(self) -> None:
        busy = self.window_.cleaner.busy(self.slot)
        if self._running:
            self.status.setText("Analisando a voz...")
        elif busy is not None:
            self.status.setText(f"Afinando... {busy:.0%} (o que você ouve muda quando terminar)")
        elif not self._analyses:
            self.status.setText("Esperando o áudio da faixa...")
        else:
            self.status.setText(HINT)

    def _follow_playhead(self) -> None:
        if self.isVisible():
            self.view.set_playhead(self.window_.engine.heard_position / self.rate)

    # --- editor -> model ----------------------------------------------------------------------

    def _set(self, values: dict, text: str = TURN) -> None:
        command = set_pedal_params(self.slot, {k: float(v) for k, v in values.items()}, text)
        if command is not None:
            self.window_.push(command)

    @property
    def working(self) -> bool:
        return bool(self._running)

    def wait(self, ms: int = 30_000) -> None:
        self._threads.waitForDone(ms)


class TunerEditors(QObject):
    """One editor per tuner pedal, opened on demand."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.open_editors: dict[FxSlot, TunerEditor] = {}

    def open(self, track: Track, slot: FxSlot) -> TunerEditor:
        editor = self.open_editors.get(slot)
        if editor is None:
            editor = self.open_editors[slot] = TunerEditor(self.window, track, slot)
            editor.closed.connect(lambda s: self.open_editors.pop(s, None))
        editor.show()
        editor.raise_()
        editor.activateWindow()
        editor.sync()
        return editor

    def close_all(self) -> None:
        for editor in list(self.open_editors.values()):
            editor.close()


def _slider(low: int, high: int) -> QSlider:
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(low, high)
    slider.setFixedWidth(110)
    return slider
