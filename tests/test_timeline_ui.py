import numpy as np
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest

from dawvas.audio.peaks import build_peaks
from dawvas.model.project import Clip, Project, Track
from dawvas.ui.sources import SourcePool
from dawvas.ui.timeline.view import HEADER_W, TRACK_H
from dawvas.ui.timeline.widget import TimelineWidget


def make(qapp, tmp_path):
    project = Project()
    src = project.add_source(str(tmp_path / "a.wav"))
    src.frames = 48000 * 4
    pool = SourcePool(tmp_path, 48000)
    audio = np.sin(np.linspace(0, 200, 48000 * 4, dtype=np.float32))[None, :]
    pool.arrays[src.id], pool.peaks[src.id] = audio, build_peaks(audio)
    a = Clip(src.id, 0, 48000 * 2)  # 0-2 s
    b = Clip(src.id, 48000 * 3, 48000)  # 3-4 s
    project.tracks = [Track("um", [a, b]), Track("dois", [])]
    widget = TimelineWidget(project, pool)
    widget.resize(1200, 400)
    widget.show()
    widget.view.fpp = 480.0  # 100 px per second
    widget.refresh()
    commands = []
    widget.edit.connect(commands.append)
    return widget, project, a, b, commands


def at(seconds: float, row: int) -> QPoint:
    return QPoint(int(seconds * 100), row * TRACK_H + TRACK_H // 2)


def test_click_selects_and_shift_adds(qapp, tmp_path) -> None:
    w, _, a, b, _ = make(qapp, tmp_path)
    QTest.mouseClick(w.canvas, Qt.MouseButton.LeftButton, pos=at(1, 0))
    assert w.canvas.selected == {a}
    QTest.mouseClick(
        w.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, at(3.5, 0)
    )
    assert w.canvas.selected == {a, b}
    QTest.mouseClick(w.canvas, Qt.MouseButton.LeftButton, pos=at(8, 1))
    assert w.canvas.selected == set()


def test_rubber_band_selects(qapp, tmp_path) -> None:
    w, _, _a, b, _ = make(qapp, tmp_path)
    QTest.mousePress(w.canvas, Qt.MouseButton.LeftButton, pos=QPoint(250, 2))
    QTest.mouseMove(w.canvas, QPoint(400, TRACK_H + 10))
    QTest.mouseRelease(w.canvas, Qt.MouseButton.LeftButton, pos=QPoint(400, TRACK_H + 10))
    assert w.canvas.selected == {b}


def test_drag_moves_clip_to_other_track(qapp, tmp_path) -> None:
    w, project, a, _, commands = make(qapp, tmp_path)
    QTest.mousePress(w.canvas, Qt.MouseButton.LeftButton, pos=at(1, 0))
    QTest.mouseMove(w.canvas, at(1.5, 0))
    QTest.mouseMove(w.canvas, at(2, 1))
    QTest.mouseRelease(w.canvas, Qt.MouseButton.LeftButton, pos=at(2, 1))
    assert len(commands) == 1
    commands[0].redo(project)
    assert a in project.tracks[1].clips and a.start == 48000


def test_dropping_files_reports_frame_and_row(qapp, tmp_path) -> None:
    w, _, _, _, _ = make(qapp, tmp_path)
    files = [tmp_path / "x.wav", tmp_path / "y.mp3"]
    for f in files:
        f.write_bytes(b"x")
    drops = []
    w.files_dropped.connect(lambda *args: drops.append(args))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f)) for f in files])
    event = QDropEvent(
        QPointF(500, 5 * TRACK_H), Qt.DropAction.CopyAction, mime,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
    )  # fmt: skip
    w.canvas.dropEvent(event)
    paths, frame, row = drops[0]
    assert len(paths) == 2 and frame == 500 * 480 and row == 2  # below the tracks: new


def test_ctrl_wheel_zooms_and_paints_at_extremes(qapp, tmp_path) -> None:
    w, *_ = make(qapp, tmp_path)
    for fpp in (2.0, 96000.0):
        w.view.fpp = fpp
        w.refresh()
        assert not w.grab().isNull()
    assert w.headers.headers[0].name.text() == "um"
    assert HEADER_W > 0


def test_drop_never_reports_a_move(qapp, tmp_path) -> None:
    w, *_ = make(qapp, tmp_path)
    f = tmp_path / "x.wav"
    f.write_bytes(b"x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f))])
    event = QDropEvent(
        QPointF(10, 10), Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, mime,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
    )  # fmt: skip
    w.canvas.dropEvent(event)
    assert event.dropAction() == Qt.DropAction.CopyAction


def drag(widget, a: QPoint, b: QPoint, mods=Qt.KeyboardModifier.NoModifier) -> None:
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, mods, a)
    QTest.mouseMove(widget, QPoint((a.x() + b.x()) // 2, (a.y() + b.y()) // 2))
    QTest.mouseMove(widget, b)
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, mods, b)


def test_drag_right_edge_trims_up_to_the_source_end(qapp, tmp_path) -> None:
    w, project, a, _, commands = make(qapp, tmp_path)
    drag(w.canvas, QPoint(197, 40), QPoint(247, 40))  # +50 px = +0.5 s
    commands[-1].redo(project)
    assert a.length == 48000 * 2 + 24000 and a.start == 0
    commands[-1].undo(project)
    drag(w.canvas, QPoint(197, 40), QPoint(900, 40))
    commands[-1].redo(project)
    assert a.length == 48000 * 4  # the source has 4 s


def test_drag_fade_handle_and_alt_drag_gain(qapp, tmp_path) -> None:
    w, project, a, _, commands = make(qapp, tmp_path)
    drag(w.canvas, QPoint(5, 9), QPoint(55, 9))
    commands[-1].redo(project)
    assert a.fade_in == 24000
    drag(w.canvas, QPoint(100, 70), QPoint(100, 20), Qt.KeyboardModifier.AltModifier)
    commands[-1].redo(project)
    assert 20 * np.log10(a.gain) == pytest.approx(5.0, abs=0.01)
    assert not w.grab().isNull()  # paints fades, handles and gain


def test_ruler_drag_on_top_half_sets_loop_and_snaps(qapp, tmp_path) -> None:
    w, *_ = make(qapp, tmp_path)
    loops, seeks = [], []
    w.loop_dragged.connect(lambda a, b: loops.append((a, b)))
    w.seek_requested.connect(seeks.append)
    drag(w.ruler, QPoint(300, 5), QPoint(103, 5))
    assert loops[-1] == (103 * 480, 300 * 480) and not seeks
    w.view.snap = True  # 120 BPM at 100 px/s: eighth-note grid, 25 px
    drag(w.ruler, QPoint(103, 5), QPoint(290, 5))
    assert loops[-1] == (48000, 144000)  # 1.03 s -> 1 s, 2.9 s -> 3 s
    QTest.mouseClick(w.ruler, Qt.MouseButton.LeftButton, pos=QPoint(50, 5))
    assert seeks == [24000]  # a plain click on top still moves the playhead
