"""Clip editing actions (Edit menu and the clip right-click menu, which also relinks
missing files)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog, QMenu, QWidget

from dawvas.model.commands import Command
from dawvas.model.edit import (
    CLIP_GAIN_DB,
    clips_at,
    duplicate_clips,
    edit_clips,
    gain_db,
    remove_clips,
    split_clips,
    state_of,
    with_gain_db,
)
from dawvas.model.project import Clip, Project, Source
from dawvas.ui import shortcuts
from dawvas.ui.timeline.canvas import ClipCanvas


class ClipActions:
    def __init__(
        self,
        parent: QWidget,
        project: Project,
        canvas: ClipCanvas,
        push: Callable[[Command], None],
        playhead: Callable[[], int],
        relink: Callable[[Source], None],
    ) -> None:
        self.parent, self.project, self.canvas = parent, project, canvas
        self._push, self._playhead, self._relink = push, playhead, relink

        def action(text: str, slot: Callable[[], None], shortcut: str | None = None) -> QAction:
            act = QAction(text, parent)
            act.triggered.connect(slot)
            if shortcut:
                act.setShortcut(shortcut)
            return act

        self.split = action("Cor&tar no playhead", self.split_at_playhead, shortcuts.SPLIT)
        self.duplicate = action("&Duplicar", self.duplicate_selected, shortcuts.DUPLICATE)
        self.delete = action("Apa&gar", self.delete_selected, shortcuts.DELETE)
        self.gain = action("Ganho do clipe...", self.ask_gain)
        self.no_fades = action("Tirar fades", self.remove_fades)
        self.locate = action("Localizar arquivo...", self.locate_missing)
        self.menu = QMenu(parent)
        self.menu.addActions([self.split, self.duplicate, self.delete])
        self.menu.addSeparator()
        self.menu.addActions([self.gain, self.no_fades])
        self.menu.addSeparator()
        self.menu.addAction(self.locate)
        self.menu.aboutToShow.connect(
            lambda: self.locate.setEnabled(self._missing_source() is not None)
        )
        canvas.clip_menu = self.menu

    def all(self) -> list[QAction]:
        return [self.split, self.duplicate, self.delete, self.gain, self.no_fades]

    def selected(self) -> list[Clip]:
        return [c for t in self.project.tracks for c in t.clips if c in self.canvas.selected]

    def _select(self, clips: list[Clip]) -> None:
        self.canvas.selected = set(clips)
        self.canvas.update()

    def split_at_playhead(self) -> None:
        """Selected clips under the playhead; with no selection, every clip under it."""
        frame = self._playhead()
        targets = self.selected() or clips_at(self.project, frame)
        command = split_clips(self.project, targets, frame)
        if command is not None:
            self._push(command)
            self._select(command.pieces)

    def duplicate_selected(self) -> None:
        command = duplicate_clips(self.project, self.selected())
        if command is not None:
            self._push(command)
            self._select([clip for _, clip in command.placements])

    def delete_selected(self) -> None:
        command = remove_clips(self.project, self.selected())
        if command is not None:
            self._push(command)

    def ask_gain(self) -> None:
        clips = self.selected()
        if not clips:
            return
        db, ok = QInputDialog.getDouble(
            self.parent, "Ganho do clipe", "Ganho (dB):", gain_db(clips[0]), *CLIP_GAIN_DB, 1
        )
        if ok:
            self._edit([(c, with_gain_db(c, db)) for c in clips], "Ganho do clipe")

    def remove_fades(self) -> None:
        changes = [(c, state_of(c)._replace(fade_in=0, fade_out=0)) for c in self.selected()]
        self._edit(changes, "Tirar fades")

    def _missing_source(self) -> Source | None:
        for clip in self.selected():
            if clip.source_id in self.canvas.pool.missing:
                return self.project.sources[clip.source_id]
        return None

    def locate_missing(self) -> None:
        source = self._missing_source()
        if source is not None:
            self._relink(source)

    def _edit(self, changes: list, text: str) -> None:
        command = edit_clips(changes, text)
        if command is not None:
            self._push(command)
