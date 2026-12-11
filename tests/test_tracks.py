"""Track commands (new, duplicate, delete, move) and their menu, shortcuts and header drag."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from dawvas.audio.engine import AudioEngine
from dawvas.audio.peaks import build_peaks
from dawvas.audio.render import render
from dawvas.audio.snapshot import build_snapshot
from dawvas.fx.chain import EffectBank, default_params
from dawvas.model import serialization
from dawvas.model.project import Clip, Frozen, FxSlot, Project, Track
from dawvas.model.tracks import duplicate_track, move_track, new_track, remove_track
from dawvas.ui.timeline.view import TRACK_H

RATE = 48000


def three_tracks() -> Project:
    p = Project()
    p.tracks = [Track(name, [Clip("s1", i * 1000, 500)]) for i, name in enumerate("abc")]
    return p


def names(p: Project) -> list[str]:
    return [t.name for t in p.tracks]


def test_new_track_is_empty_goes_under_the_selected_and_gets_a_free_name() -> None:
    p = three_tracks()
    command = new_track(p, after=p.tracks[0])
    command.redo(p)
    assert names(p) == ["a", "Faixa 4", "b", "c"] and p.tracks[1].clips == []
    new_track(p).redo(p)  # nothing selected: at the bottom
    assert names(p)[-1] == "Faixa 5"
    p.tracks[-1].name = "Faixa 6"
    new_track(p).redo(p)  # "Faixa 6" is taken
    assert names(p)[-1] == "Faixa 6 2"
    command.undo(p)
    assert "Faixa 4" not in names(p)


def test_duplicate_copies_everything_but_shares_nothing_that_changes() -> None:
    p = three_tracks()
    track = p.tracks[1]
    track.volume_db, track.pan, track.mute = -6.0, 0.4, True
    track.clips[0].name, track.clips[0].gain = "refrão", 0.5
    track.fx = [FxSlot("drive", default_params("drive"), bypass=True)]
    track.fx[0].params["targets"] = {"3": 2.0}  # the AFINADOR keeps hand-set notes in params
    track.frozen = Frozen([Clip("s0", 0, 10)], [FxSlot("delay", default_params("delay"))])
    before = list(p.tracks)
    command = duplicate_track(p, track)
    command.redo(p)
    twin = p.tracks[2]
    assert names(p) == ["a", "b", "b (cópia)", "c"]
    assert (twin.volume_db, twin.pan, twin.mute) == (-6.0, 0.4, True)
    assert [(c.name, c.gain, c.start) for c in twin.clips] == [("refrão", 0.5, 1000)]
    assert twin.clips[0] is not track.clips[0]
    assert twin.fx[0] is not track.fx[0] and twin.fx[0].bypass
    twin.fx[0].params["targets"]["3"] = -1.0  # editing the copy leaves the original alone
    assert track.fx[0].params["targets"] == {"3": 2.0}
    assert twin.frozen is not None and twin.frozen.fx[0] is not track.frozen.fx[0]
    assert duplicate_track(p, twin).track.name == "b (cópia) (cópia)"
    command.undo(p)
    assert p.tracks == before and track.fx[0].params["targets"] == {"3": 2.0}


def test_remove_and_undo_puts_the_same_track_back_in_place() -> None:
    p = three_tracks()
    middle = p.tracks[1]
    command = remove_track(p, middle)
    command.redo(p)
    assert names(p) == ["a", "c"]
    command.undo(p)
    assert p.tracks[1] is middle
    assert remove_track(p, Track("not here")) is None


def test_move_clamps_and_undo_restores_the_order() -> None:
    p = three_tracks()
    a = p.tracks[0]
    command = move_track(p, a, 99)
    command.redo(p)
    assert names(p) == ["b", "c", "a"]
    command.undo(p)
    assert names(p) == ["a", "b", "c"]
    assert move_track(p, a, -5) is None  # already on top
    move_track(p, p.tracks[2], 0).redo(p)
    assert names(p) == ["c", "a", "b"]


def test_a_duplicated_track_sounds_like_the_original() -> None:
    t = np.arange(RATE) / RATE
    sources = {"s1": (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)[None]}
    p = Project(master_limiter=False)
    p.add_source("/s1.wav").frames = RATE
    p.tracks = [Track("violão", [Clip("s1", 0, RATE)], volume_db=-3.0, pan=0.3)]
    p.tracks[0].fx = [FxSlot(k, default_params(k)) for k in ("drive", "delay", "reverb")]
    duplicate_track(p, p.tracks[0]).redo(p)
    original, twin = p.tracks

    def alone(track: Track) -> np.ndarray:
        snap = build_snapshot(p, sources, EffectBank(RATE), only=track)
        return render(snap, 0, RATE + snap.tail, RATE)

    np.testing.assert_array_equal(alone(original), alone(twin))


def test_saved_and_opened_keeps_the_new_order_and_the_copy(tmp_path) -> None:
    p = three_tracks()
    p.add_source(str(tmp_path / "s.wav"))
    p.tracks[0].clips[0].source_id = next(iter(p.sources))
    duplicate_track(p, p.tracks[0]).redo(p)
    move_track(p, p.tracks[3], 0).redo(p)
    new_track(p).redo(p)
    serialization.save(p, tmp_path / "p.dawvas")
    loaded, _ = serialization.load(tmp_path / "p.dawvas")
    assert names(loaded) == ["c", "a", "a (cópia)", "b", "Faixa 5"]


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    w = MainWindow(AudioEngine())
    w.pool.cache_dir = tmp_path / "cache"
    audio = np.linspace(-0.2, 0.4, RATE, dtype=np.float32)[None]
    source = w.project.add_source(str(tmp_path / "a.wav"))
    w.pool.arrays[source.id] = audio
    w.pool._paths[source.id] = source.path  # as if decoded
    w.pool.peaks[source.id] = build_peaks(audio)
    source.frames = RATE
    for name in ("voz", "violão"):
        w.project.tracks.append(Track(name, [Clip(source.id, 0, RATE)]))
    w.project.tracks[0].fx = [FxSlot("delay", default_params("delay"))]
    w._changed()
    w.select_track(w.project.tracks[0])
    w.resize(1000, 700)
    w.show()
    QTest.qWaitForWindowExposed(w)
    yield w
    w.undo_stack.setClean()
    w.hide()
    w.pool.cancel_all()


def test_the_menu_actions_each_make_one_undo_step(window) -> None:
    w = window
    voz = w.project.tracks[0]
    w.tracks.new.trigger()
    assert names(w.project) == ["voz", "Faixa 3", "violão"]
    assert w.selected_track is w.project.tracks[1]  # the new track is the selected one
    w.select_track(voz)
    w.tracks.duplicate.trigger()
    copy = w.selected_track
    assert copy.name == "voz (cópia)" and len(copy.fx) == 1
    assert w.rack.track is copy  # its pedals are in the rack
    w.tracks.down.trigger()
    w.tracks.delete.trigger()
    assert names(w.project) == ["voz", "Faixa 3", "violão"]
    assert w.selected_track is w.project.tracks[2]  # the one that took its place
    assert len(w.timeline.headers.headers) == 3
    for _ in range(3):  # delete, move, duplicate
        w.undo_stack.undo()
    assert names(w.project) == ["voz", "Faixa 3", "violão"]
    w.undo_stack.undo()
    assert names(w.project) == ["voz", "violão"]


def test_the_shortcuts_reach_the_selected_track(window) -> None:
    w = window
    voz = w.project.tracks[0]
    QTest.keyClick(w, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert names(w.project) == ["violão", "voz"]
    QTest.keyClick(w, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
    assert names(w.project) == ["violão", "voz", "Faixa 3"]
    w.select_track(voz)
    QTest.keyClick(w, Qt.Key.Key_Delete, Qt.KeyboardModifier.ControlModifier)
    assert names(w.project) == ["violão", "Faixa 3"]


def test_dragging_a_header_moves_the_track(window) -> None:
    w = window
    headers = w.timeline.headers
    first = headers.headers[0]
    where = QPoint(first.width() - 20, 6)  # the empty corner, not a button
    QTest.mousePress(first, Qt.MouseButton.LeftButton, pos=where)
    for dy in (4, 20, 60, TRACK_H + 10):  # past the middle of the next row
        QTest.mouseMove(first, where + QPoint(0, dy))
    QTest.mouseRelease(first, Qt.MouseButton.LeftButton, pos=where + QPoint(0, TRACK_H + 10))
    assert names(w.project) == ["violão", "voz"]
    assert [h.y() for h in headers.headers] == [headers.view.row_y(i) for i in range(2)]
    w.undo_stack.undo()
    assert names(w.project) == ["voz", "violão"]


def test_the_header_menu_greys_out_what_cannot_be_done(window) -> None:
    w = window
    w.tracks.refresh()
    assert not w.tracks.up.isEnabled() and w.tracks.down.isEnabled()
    w.select_track(None)
    w.tracks.refresh()
    assert w.tracks.new.isEnabled() and not w.tracks.delete.isEnabled()
    w.tracks.enable_all()
    w.tracks.delete.trigger()  # nothing selected: nothing happens
    assert names(w.project) == ["voz", "violão"]
