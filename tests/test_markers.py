import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from dawvas.audio.engine import AudioEngine
from dawvas.model import serialization
from dawvas.model.commands import add_marker, remove_marker
from dawvas.model.project import Project


def test_add_keeps_them_sorted_and_undoes() -> None:
    project = Project()
    for frame in (48000, 1000, 96000):
        add_marker(project, frame).redo(project)
    assert project.markers == [1000, 48000, 96000]
    assert add_marker(project, 1000) is None  # already there
    command = remove_marker(project, 48000)
    command.redo(project)
    assert project.markers == [1000, 96000]
    command.undo(project)
    assert project.markers == [1000, 48000, 96000]


def test_saved_with_the_project(tmp_path) -> None:
    project = Project(markers=[480, 96000])
    serialization.save(project, tmp_path / "a.dawvas")
    loaded, _ = serialization.load(tmp_path / "a.dawvas")
    assert loaded.markers == [480, 96000]
    data = serialization.to_dict(Project(), tmp_path)
    del data["markers"]  # a project from before markers
    assert serialization.from_dict(data, tmp_path)[0].markers == []


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    w = MainWindow(AudioEngine())
    w.resize(1000, 600)
    w.show()
    QTest.qWaitForWindowExposed(w)
    yield w
    w.hide()


def menu_action(w, text: str) -> QAction:
    return next(a for a in w.findChildren(QAction) if a.text() == text)


def test_semicolon_marks_the_playhead_and_a_click_goes_back(window) -> None:
    w = window
    ruler = w.timeline.ruler
    w.seek(w.project.rate * 2)
    w.engine.process(np.zeros((256, 2), np.float32), 256)  # the stream, stopped
    action = menu_action(w, "Adicionar &marcador")
    assert action.shortcut().toString() == ";"
    action.trigger()
    action.trigger()  # same place: no second marker
    assert w.project.markers == [w.project.rate * 2]
    assert w.undo_stack.count() == 1
    seeks = []
    ruler.seek_requested.connect(seeks.append)
    x = round(w.timeline.view.x_of(w.project.markers[0])) + 3  # a bit to the right still hits
    QTest.mouseClick(ruler, Qt.MouseButton.LeftButton, pos=QPoint(x, ruler.height() - 5))
    QTest.mouseClick(ruler, Qt.MouseButton.LeftButton, pos=QPoint(x + 40, ruler.height() - 5))
    assert seeks[0] == w.project.rate * 2  # exactly on the marker
    assert seeks[1] != w.project.rate * 2  # away from it: where it was clicked
    w.undo_stack.undo()
    assert w.project.markers == []


def test_removed_from_the_ruler(window) -> None:
    w = window
    w.push(add_marker(w.project, 4800))
    w.timeline.ruler.marker_removed.emit(4800)
    assert w.project.markers == []
    w.undo_stack.undo()
    assert w.project.markers == [4800]


def test_f1_lists_every_shortcut(window) -> None:
    from dawvas.ui import shortcuts
    from dawvas.ui.shortcuts_help import key_text, sheet_html

    keys = {v for k, v in vars(shortcuts).items() if k.isupper() and isinstance(v, str)}
    listed = {key for _, entries in shortcuts.SHEET for key, _ in entries}
    assert keys - {shortcuts.QUIT} <= listed  # Ctrl+Q is in the File menu
    html = sheet_html()
    assert "Espaço" in html and "Metrônomo".lower() in html.lower() and key_text(";") == ";"
    action = menu_action(window, "&Atalhos")
    assert action.shortcut().toString() == "F1"
    action.trigger()
    dialog = next(d for d in window.findChildren(QDialog) if d.windowTitle() == "Atalhos")
    assert dialog.isVisible()
    dialog.close()


def test_macos_file_open_event_opens_the_project(window, monkeypatch) -> None:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QFileOpenEvent

    from dawvas.app import FileOpener

    opened = []
    monkeypatch.setattr(window.files, "open", opened.append)
    opener = FileOpener(window)
    app = QCoreApplication.instance()
    app.installEventFilter(opener)
    try:
        QCoreApplication.sendEvent(app, QFileOpenEvent("/tmp/música.dawvas"))
    finally:
        app.removeEventFilter(opener)
    assert [str(p).replace("\\", "/") for p in opened] == ["/tmp/música.dawvas"]
