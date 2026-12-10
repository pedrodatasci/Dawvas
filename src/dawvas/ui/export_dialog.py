"""Export (Ctrl+R): format, range and stems, then a cancelable background render."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QMessageBox,
    QProgressDialog,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from dawvas.audio.mixer import MixSnapshot
from dawvas.audio.render import RenderCancelled, export
from dawvas.audio.snapshot import build_snapshot
from dawvas.fx.chain import EffectBank
from dawvas.model.project import Project, Track

log = logging.getLogger(__name__)

FORMAT_CHOICES = (("WAV 24-bit", ".wav"), ("FLAC 24-bit", ".flac"), ("MP3 320 kbps", ".mp3"))


def safe_name(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "track"


def export_plan(
    project: Project,
    sources: dict[str, np.ndarray],
    path: Path,
    stems: bool,
    track_sources: Callable[[Track], Mapping[str, np.ndarray]] | None = None,
) -> list[tuple[MixSnapshot, Path]]:
    """The mix to ``path``, plus one ``<name> - <track>.<ext>`` per track with audio. Each
    gets fresh pedals (never the ones playing), so every file starts from silence."""
    rate = project.rate
    plan = [(build_snapshot(project, sources, EffectBank(rate), track_sources=track_sources), path)]
    if stems:
        for i, track in enumerate(project.tracks, 1):
            snapshot = build_snapshot(
                project, sources, EffectBank(rate), only=track, track_sources=track_sources
            )
            if snapshot.tracks:
                stem = f"{path.stem} - {i:02d} {safe_name(track.name)}{path.suffix}"
                plan.append((snapshot, path.with_name(stem)))
    return plan


class ExportDialog(QDialog):
    def __init__(self, has_loop: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Exportar mixagem")
        self.format = QComboBox()
        for label, ext in FORMAT_CHOICES:
            self.format.addItem(label, ext)
        self.whole = QRadioButton("Projeto inteiro")
        self.loop = QRadioButton("Só a região de loop")
        self.whole.setChecked(True)
        self.loop.setEnabled(has_loop)
        self.stems = QCheckBox("Também exportar stems (um arquivo por track)")
        form = QFormLayout()
        form.addRow("Formato:", self.format)
        form.addRow("Trecho:", self.whole)
        form.addRow("", self.loop)
        form.addRow("", self.stems)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)


class ExportSignals(QObject):
    progress = Signal(float)
    finished = Signal()
    failed = Signal(str)


class ExportJob(QRunnable):
    def __init__(self, plan: list[tuple[MixSnapshot, Path]], start: int, end: int, rate: int):
        super().__init__()
        self.plan, self.start, self.end, self.rate = plan, start, end, rate
        self.signals = ExportSignals()
        self.cancelled = False

    def run(self) -> None:
        count = len(self.plan)
        try:
            for i, (snapshot, path) in enumerate(self.plan):

                def progress(done: float, i: int = i) -> None:
                    if self.cancelled:
                        raise RenderCancelled
                    self.signals.progress.emit((i + done) / count)

                export(snapshot, path, self.start, self.end, self.rate, progress)
        except RenderCancelled:
            return
        except Exception as exc:
            log.exception("export failed")
            self.signals.failed.emit(str(exc))
            return
        self.signals.finished.emit()


def run_export(
    parent: QWidget,
    project: Project,
    sources: dict[str, np.ndarray],
    loop: tuple[int, int] | None,
    default_dir: Path,
    track_sources: Callable[[Track], Mapping[str, np.ndarray]] | None = None,
) -> None:
    dialog = ExportDialog(loop is not None, parent)
    if not dialog.exec():
        return
    ext = dialog.format.currentData()
    label = dialog.format.currentText()
    chosen, _ = QFileDialog.getSaveFileName(
        parent, "Exportar como", str(default_dir / f"mixagem{ext}"), f"{label} (*{ext})"
    )
    if not chosen:
        return
    path = Path(chosen)
    if path.suffix.lower() != ext:
        path = path.with_name(path.name + ext)
    plan = export_plan(project, sources, path, dialog.stems.isChecked(), track_sources)
    if dialog.loop.isChecked() and loop:
        start, end = loop
    else:  # the whole song, plus the time its echoes and reverbs need to die out
        start, end = 0, project.length + plan[0][0].tail
    if end <= start:
        QMessageBox.information(parent, "Exportar", "Não há áudio para exportar.")
        return
    absent = {c.source_id for t in project.tracks for c in t.clips} - set(sources)
    if absent and (
        QMessageBox.question(
            parent,
            "Exportar",
            f"{len(absent)} arquivo(s) ainda carregando ou não encontrado(s) ficarão em silêncio."
            "\nExportar assim mesmo?",
        )
        != QMessageBox.StandardButton.Yes
    ):
        return

    job = ExportJob(plan, start, end, project.rate)
    progress = QProgressDialog("Exportando...", "Cancelar", 0, 1000, parent)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(0)
    progress.canceled.connect(lambda: setattr(job, "cancelled", True))
    job.signals.progress.connect(lambda v: progress.setValue(int(v * 1000)))

    def done() -> None:
        progress.reset()
        files = len(job.plan)
        QMessageBox.information(parent, "Exportar", f"Pronto: {files} arquivo(s) em\n{path.parent}")

    def failed(message: str) -> None:
        progress.reset()
        QMessageBox.warning(parent, "Exportar", f"A exportação falhou:\n{message}")

    job.signals.finished.connect(done)
    job.signals.failed.connect(failed)
    QThreadPool.globalInstance().start(job)
