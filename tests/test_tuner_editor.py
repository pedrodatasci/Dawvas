import time

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from dawvas.audio.engine import AudioEngine
from dawvas.clean.notes import LEAVE
from dawvas.model.project import Clip, Track
from test_tuner import E_MINOR_TUNE, melody


def settle(w, timeout: float = 60.0) -> None:
    """Real sleeps: QTest.qWait keeps the GIL and starves the worker threads."""
    end = time.monotonic() + timeout
    editors = w.tuners.open_editors.values
    while w.keys.working or w.cleaner.working or any(e.working for e in editors()):
        assert time.monotonic() < end, "timeout"
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def drag_to(view, pos: QPoint) -> None:
    """QTest.mouseMove does not reach a widget with the button held (Qt 6)."""
    at = QPointF(pos)
    held = Qt.MouseButton.LeftButton
    move = QMouseEvent(QEvent.Type.MouseMove, at, view.mapToGlobal(at), Qt.MouseButton.NoButton,
                       held, Qt.KeyboardModifier.NoModifier)  # fmt: skip
    QApplication.sendEvent(view, move)


def window_with_a_sung_track(tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    w = MainWindow(AudioEngine())
    w.cleaner.folder = tmp_path / "clean"
    voice = melody(E_MINOR_TUNE, cents=30)
    w.project.add_source("/voz.wav")
    w.pool.arrays["s1"] = voice
    w.pool._paths["s1"] = "/voz.wav"  # as if decoded
    track = Track("voz", [Clip("s1", 0, voice.shape[1])])
    w.project.tracks.append(track)
    w._changed()
    return w, track


def test_adding_the_tuner_finds_the_key_and_shows_every_note(qapp, tmp_path, monkeypatch):
    w, track = window_with_a_sung_track(tmp_path, monkeypatch)
    w.rack._add("tuner")
    slot = track.fx[0]
    editor = w.tuners.open_editors[slot]
    assert editor.isVisible() and editor.windowTitle() == "Afinador — voz"
    settle(w)
    assert w.undo_stack.undoText() == "Detectar tom"  # one step, after "Adicionar pedal"
    assert w.rack.pedals[0].switch_button.text() == "Mi menor"
    assert editor.key.currentText() == "Mi" and editor.scale.currentText() == "menor"
    blocks = list(editor.view.blocks())
    assert [round(at) for _, _, at, _ in blocks] == [m for m, _ in E_MINOR_TUNE]
    assert all(goal is not None for *_, goal in blocks)
    w.undo_stack.setClean()
    w.close()
    assert not w.tuners.open_editors


def test_notes_are_moved_and_left_alone_by_hand_and_undo(qapp, tmp_path, monkeypatch):
    w, track = window_with_a_sung_track(tmp_path, monkeypatch)
    w.rack._add("tuner")
    slot = track.fx[0]
    editor = w.tuners.open_editors[slot]
    editor.resize(1400, 600)
    settle(w)
    view = editor.view
    view.zoom = 1200 / (len(E_MINOR_TUNE) * 0.8)  # the whole tune in view
    part, note, at, _ = next(iter(view.blocks()))
    key = f"n:s1:{note.key_frame}"
    centre = view.note_rect(part, note, at).center().toPoint()
    up = centre - QPoint(0, round(2 * view.lane))
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=centre)
    drag_to(view, centre - QPoint(0, round(view.lane)))
    drag_to(view, up)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=up)
    assert slot.params[key] == round(at) + 2
    assert w.undo_stack.undoText() == "Ajustar pedal"  # the whole drag is one step
    settle(w)
    part, note, at, goal = next(iter(view.blocks()))
    assert round(at) == goal == 66  # drawn where it will now sound
    assert w.cleaner.results[(slot, "s1")] is not None  # and rendered

    QTest.mouseDClick(
        view, Qt.MouseButton.LeftButton, pos=view.note_rect(part, note, at).center().toPoint()
    )
    assert slot.params[key] == LEAVE and w.undo_stack.undoText() == "Não corrigir nota"
    assert next(iter(view.blocks()))[3] is None
    w.undo_stack.undo()
    assert slot.params[key] == 66
    w.undo_stack.undo()
    assert key not in slot.params  # back to the scale's choice
    while w.undo_stack.canUndo():  # back past "Adicionar pedal": the editor goes with it
        w.undo_stack.undo()
    QApplication.processEvents()
    assert slot not in track.fx and not w.tuners.open_editors
    settle(w)
    w.undo_stack.setClean()
    w.close()
