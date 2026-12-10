"""Clip menu → "Separar voz e instrumento": runs ``stems/worker.py`` in another process
(never the UI or audio thread), shows its progress in the status bar with a cancel button,
and adds the two stems as new tracks under the clip's track (one undo step).

Results are kept in ``~/.dawvas/stems/<key>/`` (key: the source's content, the clip's span
and the model), so separating the same span again is instant.
"""

from __future__ import annotations

import hashlib
import importlib.util
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QObject, QProcess
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLabel, QMessageBox, QProgressBar, QPushButton

from dawvas.model.commands import add_stems
from dawvas.model.project import Clip
from dawvas.stems import MODEL, MODEL_MB, STEM_FILES, models_dir, stems_dir

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow

VERSION = 2  # bump when the worker's output changes: part of the key (2: overlapping chunks)
WORKER = "dawvas.stems.worker"  # run as python -m WORKER (tests swap in a fake)
INSTALL_HINT = (
    "O separador de stems é opcional e não está instalado.\n\n"
    "Para instalar (download grande, ~1 GB), na pasta do Dawvas:\n\n"
    '    pip install -e ".[stems]"\n\n'
    "Depois, reabra o Dawvas."
)
FROZEN_HINT = (
    "O separador de stems não vem na versão empacotada do Dawvas (o modelo e o torch somam\n"
    "vários GB).\n\nPara separar, rode o Dawvas pelo Python com o extra instalado:\n\n"
    '    pip install -e ".[stems]"\n    python -m dawvas'
)
REUSED = "Esse trecho já tinha sido separado: usei o resultado guardado (é o mesmo áudio)."
PHASES = {
    "download": "Preparando o modelo...",
    "separate": "Separando voz e instrumento (leva alguns minutos)...",
}


def available() -> bool:
    """Never in the PyInstaller build: the worker runs as ``python -m``, and there is no
    Python there (and no torch)."""
    frozen = getattr(sys, "frozen", False)
    return not frozen and importlib.util.find_spec("audio_separator") is not None


class StemSplitter(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.action = QAction("Separar voz e instrumento...", window)
        self.action.triggered.connect(self.separate_selected)
        self.process: QProcess | None = None
        self._job: tuple[Clip, Path] | None = None
        self._errors = b""
        self._told_playing: bool | None = None  # what the worker was last told
        self.label = QLabel()
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setMaximumWidth(180)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.cancel)
        for widget in (self.label, self.bar, self.cancel_button):
            window.statusBar().addPermanentWidget(widget)
            widget.hide()

    @property
    def working(self) -> bool:
        return self.process is not None

    def separate_selected(self) -> None:
        clips = self.window.clips.selected()
        if len(clips) != 1:
            QMessageBox.information(self.window, "Separar", "Selecione um clipe só.")
        elif not available():
            hint = FROZEN_HINT if getattr(sys, "frozen", False) else INSTALL_HINT
            QMessageBox.information(self.window, "Separar voz e instrumento", hint)
        elif self.working:
            QMessageBox.information(self.window, "Separar", "Já está separando outro clipe.")
        elif clips[0].source_id not in self.window.pool.arrays:
            QMessageBox.information(self.window, "Separar", "O áudio ainda está carregando.")
        else:
            self.separate(clips[0])

    def separate(self, clip: Clip) -> None:
        audio = self.window.pool.arrays[clip.source_id]
        out = stems_dir() / span_key(audio, clip)
        if all((out / name).is_file() for name in STEM_FILES):
            self._job = (clip, out)
            self._add(clip, out)
            self.window.statusBar().showMessage(REUSED, 8000)
            return
        if not (models_dir() / MODEL).is_file() and not self._ask_download():
            return
        npy = _as_file(audio, _input_of(out))
        shutil.rmtree(out.with_suffix(".tmp"), ignore_errors=True)
        self._job, self._errors, self._told_playing = (clip, out), b"", None
        process = QProcess(self)
        process.readyReadStandardOutput.connect(self._read)
        process.readyReadStandardError.connect(
            lambda: self._keep_errors(bytes(process.readAllStandardError()))
        )
        process.finished.connect(self._finished)
        self.process = process
        self._show(PHASES["separate"], 0.0)
        process.start(
            sys.executable,
            ["-m", WORKER, str(npy), str(clip.source_offset), str(clip.length),
             str(out), str(models_dir())],
        )  # fmt: skip

    def set_playing(self, playing: bool) -> None:
        """The worker uses few cores while the transport plays (no clicks), all when not."""
        if self.process is not None and playing != self._told_playing:
            self.process.write(b"play\n" if playing else b"stop\n")
            self._told_playing = playing

    def cancel(self) -> None:
        if self.process is not None:
            process, self.process = self.process, None
            process.kill()
            process.waitForFinished(3000)
        if self._job is not None:
            _input_of(self._job[1]).unlink(missing_ok=True)
        self._job = None
        self._show(None)

    def _ask_download(self) -> bool:
        answer = QMessageBox.question(
            self.window,
            "Separar voz e instrumento",
            f"Na primeira vez o modelo de separação (~{MODEL_MB} MB) é baixado da internet "
            f"e guardado em {models_dir()}.\n\nA separação roda em segundo plano e leva uns "
            "8 minutos por minuto de áudio (dá para continuar usando o Dawvas).\n\nBaixar agora?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def _read(self) -> None:
        if self.process is None:
            return
        for line in bytes(self.process.readAllStandardOutput()).decode().splitlines():
            phase, _, value = line.partition(" ")
            if phase in PHASES:
                self._show(PHASES[phase], float(value))

    def _keep_errors(self, chunk: bytes) -> None:
        self._errors = (self._errors + chunk)[-4000:]

    def _finished(self, code: int, _status) -> None:
        if self.process is None:  # cancelled
            return
        self.process.deleteLater()
        self.process = None
        self._show(None)
        clip, out = self._job
        _input_of(out).unlink(missing_ok=True)
        if code != 0 or not all((out / name).is_file() for name in STEM_FILES):
            last = self._errors.decode(errors="replace").strip().splitlines()[-3:]
            QMessageBox.warning(self.window, "Separar", "A separação falhou:\n" + "\n".join(last))
            return
        self._add(clip, out)

    def _add(self, clip: Clip, out: Path) -> None:
        self._job = None
        project = self.window.project
        stems = [project.add_source(str(out / name)) for name in STEM_FILES]
        command = add_stems(project, clip, stems)
        if command is None:  # the clip was deleted (or another project opened) meanwhile
            self.window.statusBar().showMessage("O clipe não existe mais: separação descartada.")
            return
        self.window.push(command)

    def _show(self, text: str | None, value: float = 0.0) -> None:
        for widget in (self.label, self.bar, self.cancel_button):
            widget.setVisible(text is not None)
        if text is not None:
            self.label.setText(text)
            self.bar.setValue(round(value * 1000))


def span_key(audio: np.ndarray, clip: Clip) -> str:
    """The source's content (its cache file name, else its bytes), the span and the model."""
    h = hashlib.blake2b(digest_size=16)
    filename = getattr(audio, "filename", None)
    h.update(Path(filename).stem.encode() if filename else np.ascontiguousarray(audio).tobytes())
    h.update(f"{clip.source_offset}:{clip.length}:{MODEL}:{VERSION}".encode())
    return h.hexdigest()


def _input_of(out: Path) -> Path:
    """Where the source goes for the worker when it has no cache file (tests)."""
    return out.with_suffix(".input.npy")


def _as_file(audio: np.ndarray, fallback: Path) -> Path:
    """A .npy the worker can open: the source's own cache file when it has one."""
    filename = getattr(audio, "filename", None)
    if filename:
        return Path(filename)
    fallback.parent.mkdir(parents=True, exist_ok=True)
    np.save(fallback, np.asarray(audio))
    return fallback
