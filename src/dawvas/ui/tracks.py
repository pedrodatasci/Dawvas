"""Track actions: new, duplicate, rename, move and delete (menu Track and the header's menu).

They act on the selected track (the yellow header); a new or duplicated track becomes the
selected one. Every action is one undo step.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPoint
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog, QMenu

from dawvas.model.commands import set_param
from dawvas.model.project import Track
from dawvas.model.tracks import duplicate_track, move_track, new_track, remove_track
from dawvas.ui import shortcuts

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow


class TrackActions(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window

        def action(text: str, slot, shortcut: str) -> QAction:
            act = QAction(text, window)
            act.triggered.connect(slot)
            act.setShortcut(shortcut)
            window.addAction(act)  # the shortcut works with the menu closed
            return act

        self.new = action("&Nova faixa", self.add_new, shortcuts.NEW_TRACK)
        self.duplicate = action("&Duplicar faixa", self.duplicate_selected, shortcuts.DUP_TRACK)
        self.rename = action("&Renomear faixa...", self.rename_selected, shortcuts.RENAME_TRACK)
        self.up = action("Mover para &cima", lambda: self.move_selected(-1), shortcuts.TRACK_UP)
        self.down = action("Mover para &baixo", lambda: self.move_selected(1), shortcuts.TRACK_DOWN)
        self.delete = action("&Apagar faixa", self.delete_selected, shortcuts.DELETE_TRACK)
        self.menu = QMenu(window)  # the header's right-click menu
        self.menu.addActions(self.all())
        self.menu.insertSeparator(self.up)
        self.menu.insertSeparator(self.delete)
        headers = window.timeline.headers
        headers.track_menu.connect(self.show_menu)
        headers.track_moved.connect(self.move_to)

    def all(self) -> list[QAction]:
        return [self.new, self.duplicate, self.rename, self.up, self.down, self.delete]

    def refresh(self) -> None:
        """Greys out what makes no sense for the selected track (before a menu opens)."""
        tracks, track = self.window.project.tracks, self.window.selected_track
        for act in (self.duplicate, self.rename, self.delete):
            act.setEnabled(track is not None)
        self.up.setEnabled(track is not None and tracks.index(track) > 0)
        self.down.setEnabled(track is not None and tracks.index(track) < len(tracks) - 1)

    def enable_all(self) -> None:
        """After a menu closes: the shortcuts check for themselves."""
        for act in self.all():
            act.setEnabled(True)

    def show_menu(self, track: Track | None, pos: QPoint) -> None:
        if track is None:  # below the tracks: nothing to act on
            self.window.select_track(None)
        self.refresh()
        self.menu.exec(pos)
        self.enable_all()

    def _push_and_select(self, command) -> None:
        self.window.push(command)
        self.window.select_track(command.track)

    def add_new(self) -> None:
        self._push_and_select(new_track(self.window.project, self.window.selected_track))

    def duplicate_selected(self) -> None:
        track = self.window.selected_track
        if track is not None and (command := duplicate_track(self.window.project, track)):
            self._push_and_select(command)

    def rename_selected(self) -> None:
        track = self.window.selected_track
        if track is None:
            return
        name, ok = QInputDialog.getText(self.window, "Renomear faixa", "Nome:", text=track.name)
        if ok and name.strip() and name.strip() != track.name:
            self.window.push(set_param(track, "name", name.strip()))

    def move_selected(self, step: int) -> None:
        track = self.window.selected_track
        if track is not None:
            self.move_to(track, self.window.project.tracks.index(track) + step)

    def move_to(self, track: Track, index: int) -> None:
        if (command := move_track(self.window.project, track, index)) is not None:
            self.window.push(command)

    def delete_selected(self) -> None:
        track = self.window.selected_track
        if track is not None and (command := remove_track(self.window.project, track)):
            self.window.push(command)
            tracks = self.window.project.tracks  # the one that took its place, or the last
            self.window.select_track(
                tracks[min(command.index, len(tracks) - 1)] if tracks else None
            )
