import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from dawvas.audio.engine import AudioEngine
from dawvas.drums import ANALYSIS, PIECES
from dawvas.model.project import Clip, Track
from dawvas.ui import drums as drums_ui
from drum_take import RATE, drum_take


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(drums_ui, "drums_dir", lambda: tmp_path / "drums")
    w = MainWindow(AudioEngine())
    w.pool.cache_dir = tmp_path / "cache"
    audio = drum_take()["audio"]
    source = w.project.add_source(str(tmp_path / "violao.wav"))
    w.pool.arrays[source.id] = audio
    w.pool._paths[source.id] = source.path  # as if decoded
    clip = Clip(source.id, start=RATE, length=audio.shape[1] - RATE, source_offset=RATE // 2)
    w.project.tracks.append(Track("violão", [clip]))
    w._changed()
    w.clips.canvas.selected = {clip}
    yield w
    w.drums.wait()
    w.undo_stack.setClean()
    w.close()


def wait_done(w, timeout: float = 30.0) -> None:
    """Real sleeps: QTest.qWait keeps the GIL."""
    end = time.monotonic() + timeout
    while w.drums.working:
        assert time.monotonic() < end, "drums timeout"
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def folder_of(w, clip: Clip) -> Path:
    return Path(w.project.sources[clip.source_id].path).parent


def test_creating_drums_adds_a_track_per_piece_under_the_guitar(window, tmp_path) -> None:
    w = window
    (guitar_clip,) = w.project.tracks[0].clips
    w.drums.create_selected()
    assert w.drums.working
    wait_done(w)
    guitar, *drums = w.project.tracks
    assert [t.name for t in drums] == [name for name, _ in PIECES] and not guitar.mute
    for track, (_, name) in zip(drums, PIECES, strict=True):
        (c,) = track.clips
        assert (c.start, c.length, c.source_offset) == (guitar_clip.start, guitar_clip.length, 0)
        path = Path(w.project.sources[c.source_id].path)
        assert path.name == name and path.is_file() and path.parent.name == "t+0s0"
    assert (folder_of(w, drums[0].clips[0]).parent / ANALYSIS).is_file()
    assert "BPM" in w.statusBar().currentMessage()

    w.undo_stack.undo()  # one step
    assert w.project.tracks == [guitar]


def test_fixing_the_tempo_remakes_every_piece_and_undo_brings_it_back(window) -> None:
    w = window
    w.drums.create_selected()
    wait_done(w)
    drums = w.project.tracks[1:]
    clips = [t.clips[0] for t in drums]
    w.clips.canvas.selected = {clips[1]}  # on the snare: all four change
    w.drums._refresh()
    assert not w.drums.action.isEnabled() and w.drums.menu.isEnabled()
    w.drums.fix_selected(1, 0)
    wait_done(w)
    assert {folder_of(w, c).name for c in clips} == {"t+1s0"}
    assert w.undo_stack.undoText() == drums_ui.FIXES[(1, 0)]
    w.drums._refresh()
    assert not w.drums.fixes[(1, 0)].isEnabled() and w.drums.fixes[(-1, 0)].isEnabled()

    w.drums.fix_selected(0, 1)
    wait_done(w)
    assert {folder_of(w, c).name for c in clips} == {"t+1s1"}
    w.undo_stack.undo()
    w.undo_stack.undo()
    assert {folder_of(w, c).name for c in clips} == {"t+0s0"}


def test_the_same_span_again_reuses_the_grid(window) -> None:
    w = window
    w.drums.create_selected()
    wait_done(w)
    grid = folder_of(w, w.project.tracks[1].clips[0]).parent / ANALYSIS
    stamp = grid.stat().st_mtime_ns
    w.undo_stack.undo()
    w.drums.create_selected()
    wait_done(w)
    assert len(w.project.tracks) == 1 + len(PIECES) and grid.stat().st_mtime_ns == stamp


def test_a_lost_grid_is_explained(window, monkeypatch) -> None:
    w = window
    w.drums.create_selected()
    wait_done(w)
    snare = w.project.tracks[2].clips[0]
    (folder_of(w, snare).parent / ANALYSIS).unlink()
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    w.clips.canvas.selected = {snare}
    w.drums.fix_selected(-1, 0)
    wait_done(w)
    assert told and "crie a bateria de novo" in told[0]
    assert folder_of(w, snare).name == "t+0s0"


def test_a_clip_that_is_not_drums_has_no_drum_fixes(window) -> None:
    w = window
    w.drums._refresh()
    assert w.drums.action.isEnabled() and not w.drums.menu.isEnabled()
