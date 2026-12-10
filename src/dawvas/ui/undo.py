"""Wraps pure model commands into QUndoCommands."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QUndoCommand

from dawvas.model.commands import Command
from dawvas.model.project import Project

MERGEABLE_ID = 1


class ModelUndo(QUndoCommand):
    def __init__(self, command: Command, project: Project, changed: Callable[[], None]) -> None:
        super().__init__(command.text)
        self.command, self._project, self._changed = command, project, changed

    def redo(self) -> None:
        self.command.redo(self._project)
        self._changed()

    def undo(self) -> None:
        self.command.undo(self._project)
        self._changed()

    def id(self) -> int:
        return MERGEABLE_ID if hasattr(self.command, "try_merge") else -1

    def mergeWith(self, other: QUndoCommand) -> bool:
        return isinstance(other, ModelUndo) and self.command.try_merge(other.command)
