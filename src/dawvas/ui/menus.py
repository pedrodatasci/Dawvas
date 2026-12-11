"""The menu bar (the actions call into the main window)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMessageBox

from dawvas import __version__
from dawvas.model.commands import add_marker, remove_marker
from dawvas.ui import shortcuts
from dawvas.ui.preferences import change_output
from dawvas.ui.shortcuts_help import ShortcutsDialog
from dawvas.ui.sketch_test import SketchTest

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow


def build_menus(w: MainWindow) -> None:
    bar = w.menuBar()

    def action(text: str, slot, shortcut: str | None = None, checkable=False) -> QAction:
        act = QAction(text, w)
        act.triggered.connect(slot)
        act.setCheckable(checkable)
        if shortcut:
            act.setShortcut(shortcut)
        return act

    file_menu = bar.addMenu("&Arquivo")
    file_menu.addAction(action("&Novo projeto", w.files.new, shortcuts.NEW))
    file_menu.addAction(action("&Abrir projeto...", lambda: w.files.open(), shortcuts.OPEN))
    file_menu.addAction(action("&Salvar", w.files.save, shortcuts.SAVE))
    file_menu.addAction(action("Salvar c&omo...", w.files.save_as, shortcuts.SAVE_AS))
    file_menu.addSeparator()
    file_menu.addAction(action("&Importar áudio...", w.files.import_audio, shortcuts.IMPORT))
    file_menu.addAction(action("&Exportar mixagem...", w.files.export, shortcuts.EXPORT))
    file_menu.addSeparator()
    file_menu.addAction(action("Sai&r", w.close, shortcuts.QUIT))

    edit_menu = bar.addMenu("&Editar")
    undo = w.undo_stack.createUndoAction(w, "Desfazer")
    undo.setShortcut(shortcuts.UNDO)
    redo = w.undo_stack.createRedoAction(w, "Refazer")
    redo.setShortcut(shortcuts.REDO)
    edit_menu.addActions([undo, redo])
    edit_menu.addSeparator()
    edit_menu.addActions(w.clips.all())
    edit_menu.addSeparator()
    w.snap_action = action("Snap na &grade", w.set_snap, shortcuts.SNAP, True)
    w.snap_action.setIconText("Grade (G)")
    edit_menu.addAction(w.snap_action)
    edit_menu.addSeparator()
    prefs = action("&Preferências...", lambda: change_output(w, w.engine))
    prefs.setShortcut(shortcuts.PREFERENCES)
    edit_menu.addAction(prefs)

    track_menu = bar.addMenu("Trac&k")
    track_menu.addActions(w.tracks.all())
    track_menu.insertSeparator(w.tracks.up)
    track_menu.insertSeparator(w.tracks.delete)
    track_menu.addSeparator()
    track_menu.addAction(action("Mute", lambda: w.toggle_selected("mute"), shortcuts.MUTE))
    track_menu.addAction(action("Solo", lambda: w.toggle_selected("solo"), shortcuts.SOLO))
    track_menu.addSeparator()
    track_menu.addActions([w.freezer.freeze_action, w.freezer.unfreeze_action])
    track_menu.aboutToShow.connect(w.freezer.refresh)
    track_menu.aboutToShow.connect(w.tracks.refresh)
    track_menu.aboutToHide.connect(w.tracks.enable_all)

    transport_menu = bar.addMenu("&Transporte")
    transport_menu.addAction(action("Tocar / Parar", w.engine.toggle, shortcuts.PLAY_STOP))
    transport_menu.addAction(action("Voltar ao início", w.go_home, shortcuts.HOME))
    w.loop_action = action("&Loop", w.set_loop, shortcuts.LOOP, True)
    w.loop_action.setIconText("Loop (L)")
    transport_menu.addAction(w.loop_action)
    transport_menu.addAction(w.metronome.action)
    transport_menu.addAction(action("Adicionar &marcador", lambda: mark(w), shortcuts.MARKER))
    w.timeline.ruler.marker_removed.connect(lambda m: w.push(remove_marker(w.project, m)))
    w.limiter_action = action("Limitador no master (-1 dB)", w.set_limiter, None, True)
    w.limiter_action.setIconText("Limitador")
    w.limiter_action.setChecked(w.project.master_limiter)
    transport_menu.addAction(w.limiter_action)
    w.transport.set_toggles(w.limiter_action, w.loop_action, w.snap_action)
    w.transport.add_metronome(w.metronome.action, w.metronome.volume)

    help_menu = bar.addMenu("Aj&uda")
    keys = ShortcutsDialog(w)
    help_menu.addAction(action("&Atalhos", lambda: (keys.show(), keys.raise_()), shortcuts.HELP))
    sketch = SketchTest(w)
    help_menu.addAction(action("Teste do traço...", lambda: (sketch.show(), sketch.raise_())))
    help_menu.addAction(action("Sobre o Dawvas", lambda: show_about(w)))


def mark(w: MainWindow) -> None:
    """A marker where the playhead is heard (not where the audio thread has read ahead)."""
    if (command := add_marker(w.project, w.engine.heard_position)) is not None:
        w.push(command)


def show_about(w: MainWindow) -> None:
    QMessageBox.about(
        w,
        "Sobre o Dawvas",
        f"Dawvas {__version__}\n\nUma DAW simples, leve e tosca de propósito.\nLicença: GPLv3.",
    )
