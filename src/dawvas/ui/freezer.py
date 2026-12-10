"""Track menu → "Congelar track": renders the selected track through its pedals (in the
background, before its fader) to ``~/.dawvas/frozen/``, then swaps it for that one clip, its
pedals put aside (one undo step). "Descongelar track" brings them back. The first way out
when the CPU can't keep up (CLAUDE.md).

A float WAV: pedals can go past 0 dBFS before the fader, and the file must not clip there.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from pedalboard.io import AudioFile
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMessageBox

from dawvas.audio.render import blocks
from dawvas.audio.snapshot import MICRO_FADE, track_snapshot
from dawvas.fx.chain import EffectBank
from dawvas.model.freeze import freeze, span, unfreeze
from dawvas.model.project import Track
from dawvas.ui.cleaning import working

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow

TITLE = "Congelar track"
SILENT = 1e-5  # -100 dBFS: the pedals have stopped ringing
QUIET_S = 0.5  # ...for this long
MAX_TAIL_S = 30


def frozen_dir() -> Path:
    """Renders live here, not in the cache: projects point at these files."""
    return Path.home() / ".dawvas" / "frozen"


class _Signals(QObject):
    progress = Signal(float)
    done = Signal(object, object, int, int, object)  # track, path, start, frames, signature
    failed = Signal(str)


class _Job(QRunnable):
    def __init__(self, track: Track, snapshot, start: int, end: int, rate: int, path: Path):
        super().__init__()
        self.track, self.snapshot, self.start, self.end = track, snapshot, start, end
        self.signature = signature(track)
        self.rate, self.path = rate, path
        self.signals = _Signals()

    def run(self) -> None:
        try:
            audio = self._render()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".parcial.wav")
            with AudioFile(str(tmp), "w", self.rate, audio.shape[0], bit_depth=32) as f:
                f.write(audio)
            os.replace(tmp, self.path)
        except Exception as error:  # shown to the user, the app goes on
            self.signals.failed.emit(str(error))
            return
        self.signals.done.emit(self.track, self.path, self.start, audio.shape[1], self.signature)

    def _render(self) -> np.ndarray:
        """From ``start`` to ``end``, then on while the pedals still ring (a tail estimate
        stops 60 dB down; cutting there is audible on a quiet passage), up to MAX_TAIL_S."""
        span, chunks, quiet = self.end - self.start, [], 0
        limit = self.end + MAX_TAIL_S * self.rate
        for pos, chunk in blocks(self.snapshot, self.start, limit, self.rate):
            chunks.append(chunk.copy())
            self.signals.progress.emit(min(1.0, (pos - self.start) / span))
            quiet = quiet + chunk.shape[1] if np.abs(chunk).max() < SILENT else 0
            if pos >= self.end and quiet >= QUIET_S * self.rate:
                break
        return np.concatenate(chunks, axis=1)


class TrackFreezer(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.freeze_action = QAction("Congelar track (renderiza os pedais)", window)
        self.freeze_action.triggered.connect(self.freeze_selected)
        self.unfreeze_action = QAction("Descongelar track", window)
        self.unfreeze_action.triggered.connect(self.unfreeze_selected)
        self._threads = QThreadPool(self)
        self._threads.setMaxThreadCount(1)
        self._job: _Job | None = None

    @property
    def working(self) -> bool:
        return self._job is not None

    def wait(self) -> None:
        self._threads.waitForDone(60_000)

    def refresh(self) -> None:
        """Enables the menu items for the selected track."""
        track = self.window.selected_track
        frozen = track is not None and track.frozen is not None
        self.freeze_action.setEnabled(track is not None and not frozen and not self.working)
        self.unfreeze_action.setEnabled(frozen)

    def freeze_selected(self) -> None:
        track, w = self.window.selected_track, self.window
        if track is None or track.frozen is not None or self.working:
            return
        reach = span(track)
        if reach is None:
            QMessageBox.information(w, TITLE, "Essa track não tem clipes.")
            return
        if any(w.cleaner.busy(slot) is not None for slot in working(track)):
            QMessageBox.information(
                w, TITLE, "A limpeza ou o afinador ainda está processando essa track: espere."
            )
            return
        if any(c.source_id not in w.pool.arrays for c in track.clips):
            QMessageBox.information(w, TITLE, "O áudio dessa track ainda está carregando.")
            return
        project = w.project
        snapshot = track_snapshot(project, track, w.pool.arrays, EffectBank(project.rate),
                                  w.sources_for)  # fmt: skip
        start = max(0, reach[0] - MICRO_FADE)  # the render's own fade-in lands on silence
        end = reach[1] + snapshot.tail + MICRO_FADE
        path = frozen_dir() / uuid.uuid4().hex[:12] / f"{_safe(track.name)} congelada.wav"
        job = _Job(track, snapshot, start, end, project.rate, path)
        job.signals.progress.connect(
            lambda v: w.statusBar().showMessage(f"Congelando “{track.name}”... {v:.0%}")
        )
        job.signals.done.connect(self._done)
        job.signals.failed.connect(self._failed)
        self._job = job
        self.refresh()
        self._threads.start(job)

    def unfreeze_selected(self) -> None:
        track = self.window.selected_track
        if track is not None and (command := unfreeze(self.window.project, track)):
            self.window.push(command)
            self.refresh()

    def _done(self, track: Track, path: Path, start: int, frames: int, before) -> None:
        self._job = None
        command = None
        if signature(track) == before:  # not edited while it rendered
            source = self.window.project.add_source(str(path))
            source.frames = frames
            command = freeze(self.window.project, track, source, start)
        if command is None:  # deleted or changed meanwhile
            self.window.statusBar().showMessage("A track mudou: congelamento descartado.", 6000)
        else:
            self.window.push(command)
            self.window.statusBar().showMessage(
                f"“{track.name}” congelada: os pedais não gastam mais CPU. "
                "Track → Descongelar para mexer de novo.",
                8000,
            )
        self.refresh()

    def _failed(self, message: str) -> None:
        self._job = None
        self.window.statusBar().clearMessage()
        QMessageBox.warning(self.window, TITLE, f"Não deu para congelar:\n{message}")
        self.refresh()


def _safe(name: str) -> str:
    """A track name that works as a file name."""
    kept = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in name).strip()
    return kept or "track"


def signature(track: Track) -> tuple:
    """Everything a render of ``track`` depends on (its clips and pedals, as they are)."""
    clips = tuple(
        (c.source_id, c.start, c.length, c.source_offset, c.gain, c.fade_in, c.fade_out)
        for c in track.clips
    )
    fx = tuple((f.kind, tuple(sorted(f.params.items())), f.bypass) for f in track.fx)
    return clips, fx
