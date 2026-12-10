"""Clip menu: Normalizar, Inverter, Renomear, Cor (every one undoable).

Inverter never rewrites the file: the clip's region, reversed, goes to a float WAV of its own
in ``~/.dawvas/reversed/`` and the clip moves to it. Undo moves it back.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from pedalboard.io import AudioFile
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox

from dawvas.model.clip_props import color_clips, normalize_clips, rename_clips, reverse_clip
from dawvas.model.project import Clip, Track
from dawvas.ui.timeline.clip_paint import CLIP_COLORS

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow


TAG = " invertido"


def reversed_dir() -> Path:
    """Outside the cache: projects point at these files."""
    return Path.home() / ".dawvas" / "reversed"


def _swatch(color: QColor) -> QIcon:
    pixmap = QPixmap(14, 14)
    pixmap.fill(color)
    return QIcon(pixmap)


class ClipExtras(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.normalize = QAction("Normalizar", window)
        self.normalize.triggered.connect(self.normalize_selected)
        self.reverse = QAction("Inverter (tocar de trás para frente)", window)
        self.reverse.triggered.connect(self.reverse_selected)
        self.rename = QAction("Renomear...", window)
        self.rename.triggered.connect(self.rename_selected)
        self.colors = QMenu("Cor", window)
        for key, (name, color) in CLIP_COLORS.items():
            act = self.colors.addAction(_swatch(color), name)
            act.triggered.connect(lambda _=False, k=key: self.color_selected(k))
        menu = window.clips.menu
        first = menu.actions()[0] if menu.actions() else None
        for act in (self.normalize, self.reverse, self.rename):
            menu.insertAction(first, act)
        menu.insertMenu(first, self.colors)
        menu.insertSeparator(first)
        menu.aboutToShow.connect(self.refresh)

    def _placed(self) -> list[tuple[Track, Clip]]:
        """Selected clips whose audio is here (not loading, not missing)."""
        w = self.window
        arrays = w.pool.arrays
        return [(t, c) for t in w.project.tracks for c in t.clips
                if c in w.timeline.canvas.selected and c.source_id in arrays]  # fmt: skip

    def refresh(self) -> None:
        ready = bool(self._placed())
        self.normalize.setEnabled(ready)
        self.reverse.setEnabled(ready)
        picked = bool(self.window.clips.selected())
        self.rename.setEnabled(picked)
        self.colors.setEnabled(picked)

    def normalize_selected(self) -> None:
        """Peak at -1 dBFS, measured on what the clip plays (the cleaned copy, if any)."""
        w = self.window
        peaks = {}
        for track, clip in self._placed():
            audio = w.sources_for(track).get(clip.source_id, w.pool.arrays[clip.source_id])
            region = audio[:, clip.source_offset : clip.source_offset + clip.length]
            peaks[clip] = float(np.abs(region).max()) if region.size else 0.0
        if (command := normalize_clips(peaks)) is not None:
            w.push(command)

    def rename_selected(self) -> None:
        w = self.window
        clips = w.clips.selected()
        if not clips:
            return
        current = clips[0].name or w.project.sources[clips[0].source_id].name
        name, ok = QInputDialog.getText(
            w, "Renomear clipe", "Nome (vazio = nome do arquivo):", text=current
        )
        if ok and (command := rename_clips(clips, name)) is not None:
            w.push(command)

    def color_selected(self, key: str) -> None:
        if (command := color_clips(self.window.clips.selected(), key)) is not None:
            self.window.push(command)

    def reverse_selected(self) -> None:
        w = self.window
        placed = self._placed()
        if not placed:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for _, clip in placed:
                self._reverse(clip)
        except OSError as error:
            QMessageBox.warning(w, "Inverter clipe", f"Não deu para inverter:\n{error}")
        finally:
            QApplication.restoreOverrideCursor()

    def _reverse(self, clip: Clip) -> None:
        w = self.window
        source = w.project.sources[clip.source_id]
        audio = w.pool.arrays[clip.source_id]
        region = np.ascontiguousarray(
            audio[:, clip.source_offset : clip.source_offset + clip.length][:, ::-1]
        )
        stem = Path(source.path).stem
        stem = stem[: -len(TAG)] if stem.endswith(TAG) else f"{stem}{TAG}"  # back and forth
        path = reversed_dir() / uuid.uuid4().hex[:12] / f"{stem}.wav"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".parcial.wav")
        with AudioFile(str(tmp), "w", w.project.rate, region.shape[0], bit_depth=32) as f:
            f.write(region)  # float: a decoded mp3 can go past 0 dBFS
        os.replace(tmp, path)
        new = w.project.add_source(str(path))
        new.frames = region.shape[1]
        w.push(reverse_clip(clip, new.id))  # the pool decodes it like any import
