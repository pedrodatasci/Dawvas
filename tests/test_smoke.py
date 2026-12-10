import dawvas


def test_version() -> None:
    assert dawvas.__version__


def test_main_window(qapp) -> None:
    from dawvas.audio.engine import AudioEngine
    from dawvas.ui.main_window import MainWindow

    window = MainWindow(AudioEngine())  # stream not opened: no sound card needed
    assert window.windowTitle() == "Sem título — Dawvas"
    menus = [a.text().replace("&", "") for a in window.menuBar().actions()]
    assert menus == ["Arquivo", "Editar", "Track", "Transporte", "Ajuda"]


def test_preferences_dialog_lists_devices(qapp) -> None:
    from dawvas.audio.engine import AudioEngine
    from dawvas.ui.preferences import PreferencesDialog

    dialog = PreferencesDialog(AudioEngine())
    assert dialog.blocksize.currentData() == 1024
    device, blocksize = dialog.chosen()
    assert blocksize == 1024
    if dialog.device.count():  # machines without sound cards still pass
        assert device is not None


def test_split_duplicate_delete_and_undo_from_the_window(qapp) -> None:
    from dawvas.audio.engine import AudioEngine
    from dawvas.model.project import Clip, Track
    from dawvas.ui.main_window import MainWindow

    window = MainWindow(AudioEngine())
    clip = Clip("s1", 0, 48000)
    window.project.add_source("/a.wav").frames = 48000
    window.project.tracks.append(Track("t", [clip]))
    window.engine.position = 12000
    window.clips.split_at_playhead()  # nothing selected: cuts what is under the playhead
    track = window.project.tracks[0]
    assert len(track.clips) == 2 and window.timeline.canvas.selected == set(track.clips)
    window.clips.duplicate_selected()
    assert len(track.clips) == 4 and track.clips[-1].start == 60000
    window.clips.delete_selected()
    assert len(track.clips) == 2
    for _ in range(3):
        window.undo_stack.undo()
    assert track.clips == [clip] and clip.length == 48000
    window.transport.bpm.setValue(90)
    assert window.project.bpm == 90
    window.undo_stack.undo()
    assert window.project.bpm == 120 and window.transport.bpm.value() == 120
    shortcuts = {a.shortcut().toString() for a in window.clips.all()}
    assert {"Ctrl+E", "Ctrl+D", "Del"} <= shortcuts


def test_g_and_l_toggle_snap_and_loop(qapp) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from dawvas.audio.engine import AudioEngine
    from dawvas.ui.main_window import MainWindow

    window = MainWindow(AudioEngine())
    window.show()
    QTest.qWaitForWindowExposed(window)
    view = window.timeline.view
    QTest.keyClick(window, Qt.Key.Key_G)
    QTest.keyClick(window, Qt.Key.Key_L)
    assert view.snap and view.loop_on
    assert view.loop == (0, 4 * 96000)  # 4 bars of 4/4 at 120 BPM from the playhead's bar
    QTest.keyClick(window, Qt.Key.Key_L)
    assert not view.loop_on and view.loop is not None  # the region stays for next time
    window.close()
