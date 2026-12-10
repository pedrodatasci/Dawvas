"""AFINADOR → "Detectar tom": the key and scale from the track's own voice and the other
tracks' notes, the band's tuning from the other tracks, measured in the background and
applied as one undo step. Runs by itself when the tuner is added.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from dawvas.clean.key import estimate_key, estimate_reference
from dawvas.clean.tuner import SCALES
from dawvas.fx.params import NOTE_NAMES
from dawvas.model.pedals import set_pedal_params
from dawvas.model.project import FxSlot, Track

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow

SURE = 0.6  # a key profile match under this is shown as a guess


class _Signals(QObject):
    done = Signal(object, object, object)  # slot, (key, scale, confidence) | None, ref cents


class _Job(QRunnable):
    def __init__(self, slot: FxSlot, voice: np.ndarray, others: list[np.ndarray], rate: int):
        super().__init__()
        self.slot, self.voice, self.others, self.rate = slot, voice, others, rate
        self.signals = _Signals()

    def run(self) -> None:
        reference = estimate_reference(self.others, self.rate)
        found = estimate_key(self.voice, self.rate, reference, self.others)
        self.signals.done.emit(self.slot, found, reference)


class KeyDetector(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self._threads = QThreadPool(self)
        self._threads.setMaxThreadCount(1)
        self._running: set[FxSlot] = set()

    @property
    def working(self) -> bool:
        return bool(self._running)

    def detect(self, track: Track, slot: FxSlot) -> None:
        arrays = self.window.pool.arrays
        parts = [
            np.asarray(arrays[c.source_id])[:, c.source_offset : c.source_offset + c.length]
            for c in track.clips
            if c.source_id in arrays
        ]
        if not parts or slot in self._running:
            if not parts:
                self.window.statusBar().showMessage("Detectar tom: a faixa não tem áudio pronto.")
            return
        voice = np.concatenate([p.mean(axis=0, keepdims=True) for p in parts], axis=1)
        others = {
            c.source_id: arrays[c.source_id]
            for t in self.window.project.tracks
            if t is not track
            for c in t.clips
            if c.source_id in arrays
        }
        self._running.add(slot)
        job = _Job(slot, voice, list(others.values()), self.window.engine.rate)
        job.signals.done.connect(self._done)
        self.window.statusBar().showMessage("Detectando o tom da voz...")
        self._threads.start(job)

    def wait(self, ms: int = 30_000) -> None:
        self._threads.waitForDone(ms)

    def _done(self, slot: FxSlot, found, reference: float) -> None:
        self._running.discard(slot)
        if not any(slot in t.fx for t in self.window.project.tracks):
            return  # the pedal was removed meanwhile
        if found is None:
            self.window.statusBar().showMessage("Detectar tom: não achei canto nessa faixa.")
            return
        key, scale, confidence = found
        values = {"key": float(key), "scale": float(scale), "ref": round(reference, 1)}
        command = set_pedal_params(slot, values, "Detectar tom")
        if command is not None:
            self.window.push(command)
        name = f"{NOTE_NAMES[key]} {tuple(SCALES)[scale]}"
        doubt = " (pouca certeza: confira o tom no editor)" if confidence < SURE else ""
        self.window.statusBar().showMessage(
            f"Tom detectado: {name}{doubt} · afinação da banda: {reference:+.0f} cents"
        )
