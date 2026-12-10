"""Clip menu → "Criar bateria": finds the beats of a guitar clip (played without a click: the
tempo drifts and the drums follow it) and adds one track per drum piece right under it,
playing along (one undo step). On a drum clip, "Bateria" → half / double tempo or move the
"1": made again from the grid found the first time, swapped in as one undo step.

Results live in ``~/.dawvas/drums/<key>/`` (key: the source's content, the clip's span,
VERSION): ``grade.json`` (the beats found) and a folder per variant (``t+0s0/``...) holding
one FLAC per piece. Making the same drums again is instant.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from pedalboard.io import AudioFile
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QMessageBox

from dawvas.drums import ANALYSIS, PIECES, VERSION, drums_dir, parse_variant, variant_name
from dawvas.drums.grid import Grid, analyse
from dawvas.drums.kit import render
from dawvas.model.commands import add_drums, swap_sources
from dawvas.model.project import Clip, Source

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow

TITLE = "Bateria"
FIXES = {  # (tempo step, "1" shift) -> undo text
    (-1, 0): "Bateria: metade do tempo",
    (1, 0): "Bateria: dobro do tempo",
    (0, 1): 'Bateria: deslocar o "1"',
}


class _Signals(QObject):
    progress = Signal(float)
    done = Signal(object, object)  # job, folder of the variant
    failed = Signal(object, str)


class _Job(QRunnable):
    """Analyses the take (unless its grid is saved) and writes one variant's pieces."""

    def __init__(self, base: Path, tempo: int, shift: int, audio, length: int, rate: int):
        super().__init__()
        self.base, self.tempo, self.shift = base, tempo, shift
        self.audio, self.length, self.rate = audio, length, rate
        self.signals = _Signals()
        self.purpose: tuple = ()  # what to do with the result, kept by DrumMaker

    def run(self) -> None:
        try:
            self.signals.done.emit(self, self._make())
        except Exception as error:
            self.signals.failed.emit(self, str(error))

    def _make(self) -> Path:
        saved = self.base / ANALYSIS
        if saved.is_file():
            grid = Grid.load(saved)
        elif self.audio is None:
            raise RuntimeError("a grade de tempos sumiu: crie a bateria de novo pelo violão")
        else:
            grid = analyse(self.audio, self.rate, self.signals.progress.emit)
            self.base.mkdir(parents=True, exist_ok=True)
            grid.save(saved)
        out = self.base / variant_name(self.tempo, self.shift)
        if not complete(out):
            tracks = render(grid, self.tempo, self.shift, self.length, self.rate)
            tmp = out.with_suffix(".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            for (_, name), x in zip(PIECES, tracks, strict=True):
                with AudioFile(str(tmp / name), "w", self.rate, 1, bit_depth=24) as f:
                    f.write(x)
            shutil.rmtree(out, ignore_errors=True)
            os.replace(tmp, out)
        return out


class DrumMaker(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.action = QAction("Criar bateria (segue o violão)", window)
        self.action.triggered.connect(self.create_selected)
        self.menu = QMenu(TITLE, window)
        self.fixes: dict[tuple[int, int], QAction] = {}
        for change, text in FIXES.items():
            act = self.menu.addAction(text.removeprefix("Bateria: ").capitalize())
            act.triggered.connect(lambda _=False, c=change: self.fix_selected(*c))
            self.fixes[change] = act
        window.clips.menu.aboutToShow.connect(self._refresh)
        self._threads = QThreadPool(self)
        self._threads.setMaxThreadCount(1)
        self._job: _Job | None = None

    @property
    def working(self) -> bool:
        return self._job is not None

    def wait(self) -> None:
        self._threads.waitForDone(30_000)

    def create_selected(self) -> None:
        clip = self._one_clip()
        if clip is None:
            return
        arrays = self.window.pool.arrays
        if clip.source_id not in arrays:
            QMessageBox.information(self.window, TITLE, "O áudio ainda está carregando.")
            return
        source = arrays[clip.source_id]
        audio = np.array(source[:, clip.source_offset : clip.source_offset + clip.length])
        base = drums_dir() / span_key(source, clip)
        self._start(_Job(base, 0, 0, audio, clip.length, self.window.project.rate), ("add", clip))
        self.window.statusBar().showMessage("Procurando os tempos do violão...")

    def fix_selected(self, tempo_step: int, shift: int) -> None:
        clip = self._one_clip()
        if clip is None:
            return
        found = drum_variant(self.window.project.sources[clip.source_id])
        if found is None:
            QMessageBox.information(self.window, TITLE, "Esse clipe não é de uma bateria criada.")
            return
        base, tempo, old_shift = found
        new_tempo = max(-1, min(1, tempo + tempo_step))
        if new_tempo == tempo and not shift:
            return
        length = self.window.project.sources[clip.source_id].frames or clip.length
        job = _Job(base, new_tempo, (old_shift + shift) % 4, None, length, self.window.project.rate)
        old = base / variant_name(tempo, old_shift)
        self._start(job, ("swap", old, FIXES[(tempo_step, shift)]))
        self.window.statusBar().showMessage("Refazendo a bateria...")

    def _one_clip(self) -> Clip | None:
        clips = self.window.clips.selected()
        if len(clips) != 1:
            QMessageBox.information(self.window, TITLE, "Selecione um clipe só.")
        elif self.working:
            QMessageBox.information(self.window, TITLE, "Já está fazendo uma bateria.")
        else:
            return clips[0]
        return None

    def _start(self, job: _Job, purpose: tuple) -> None:
        job.purpose = purpose
        job.signals.progress.connect(self._progress)
        job.signals.done.connect(self._done)
        job.signals.failed.connect(self._failed)
        self._job = job
        self._threads.start(job)

    def _progress(self, value: float) -> None:
        self.window.statusBar().showMessage(f"Procurando os tempos do violão... {value:.0%}")

    def _failed(self, job: _Job, message: str) -> None:
        self._job = None
        self.window.statusBar().clearMessage()
        QMessageBox.warning(self.window, TITLE, f"Não deu para fazer a bateria:\n{message}")

    def _done(self, job: _Job, out: Path) -> None:
        self._job = None
        project = self.window.project
        sources = {name: project.add_source(str(out / name)) for _, name in PIECES}
        if job.purpose[0] == "add":
            clip = job.purpose[1]
            pieces = [(track, sources[name]) for track, name in PIECES]
            command = add_drums(project, clip, pieces)
            done = f"Bateria criada (~{_bpm(job.base)} BPM, seguindo o violão)."
        else:
            old, text = job.purpose[1], job.purpose[2]
            ids = {
                s.id: sources[Path(s.path).name].id
                for s in list(project.sources.values())
                if Path(s.path).parent == old and Path(s.path).name in sources
            }
            command = swap_sources(project, ids, text)
            done = text + "."
        if command is None:  # the clip was deleted (or another project opened) meanwhile
            self.window.statusBar().showMessage("O clipe não existe mais: bateria descartada.")
            return
        self.window.push(command)
        self.window.statusBar().showMessage(done, 8000)

    def _refresh(self) -> None:
        clips = self.window.clips.selected()
        found = None
        if len(clips) == 1:
            found = drum_variant(self.window.project.sources.get(clips[0].source_id))
        self.action.setEnabled(len(clips) == 1 and found is None and not self.working)
        self.menu.setEnabled(found is not None and not self.working)
        if found is not None:
            tempo = found[1]
            self.fixes[(-1, 0)].setEnabled(tempo > -1)
            self.fixes[(1, 0)].setEnabled(tempo < 1)


def drum_variant(source: Source | None) -> tuple[Path, int, int] | None:
    """(the drums' folder, tempo step, "1" shift) of a source made here, else None."""
    if source is None:
        return None
    path = Path(source.path)
    found = parse_variant(path.parent.name)
    if found is None or path.parent.parent.parent != drums_dir():
        return None
    if path.name not in {name for _, name in PIECES}:
        return None
    return path.parent.parent, *found


def span_key(audio: np.ndarray, clip: Clip) -> str:
    """The source's content (its cache file name, else its bytes) and the clip's span."""
    h = hashlib.blake2b(digest_size=16)
    filename = getattr(audio, "filename", None)
    h.update(Path(filename).stem.encode() if filename else np.ascontiguousarray(audio).tobytes())
    h.update(f"{clip.source_offset}:{clip.length}:drums{VERSION}".encode())
    return h.hexdigest()


def complete(folder: Path) -> bool:
    return all((folder / name).is_file() for _, name in PIECES)


def _bpm(base: Path) -> int:
    try:
        return round(Grid.load(base / ANALYSIS).bpm)
    except (OSError, ValueError, KeyError, TypeError):
        return 0
