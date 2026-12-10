import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from dawvas.audio.engine import AudioEngine
from dawvas.model.commands import STEM_TRACKS
from dawvas.model.project import Clip, Track
from dawvas.stems import MODEL, STEM_FILES
from dawvas.stems.worker import MODEL_RATE, _back
from dawvas.ui import stems as stems_ui

TESTS = Path(__file__).parent


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(stems_ui, "stems_dir", lambda: tmp_path / "stems")
    monkeypatch.setattr(stems_ui, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(stems_ui, "available", lambda: True)
    monkeypatch.setattr(stems_ui, "WORKER", "fake_stem_worker")
    monkeypatch.setenv("PYTHONPATH", str(TESTS))
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / MODEL).write_bytes(b"")  # no download question
    w = MainWindow(AudioEngine())
    w.pool.cache_dir = tmp_path / "cache"
    audio = np.random.default_rng(0).uniform(-0.5, 0.5, (2, 48_000)).astype(np.float32)
    source = w.project.add_source(str(tmp_path / "song.wav"))
    w.pool.arrays[source.id] = audio
    w.pool._paths[source.id] = source.path  # as if decoded
    clip = Clip(source.id, start=24_000, length=30_000, source_offset=6_000, gain=0.5)
    w.project.tracks.append(Track("song", [clip]))
    w._changed()
    w.clips.canvas.selected = {clip}
    yield w
    w.stems.cancel()
    w.undo_stack.setClean()
    w.close()


def wait_done(w, timeout: float = 30.0) -> None:
    """Real sleeps: QTest.qWait keeps the GIL."""
    end = time.monotonic() + timeout
    while w.stems.working:
        assert time.monotonic() < end, "stems timeout"
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def test_separating_adds_two_tracks_under_the_clip_and_mutes_it(window, tmp_path) -> None:
    w = window
    w.stems.separate_selected()
    assert w.stems.working and w.stems.bar.isVisibleTo(w)
    wait_done(w)
    song, voice, instrument = w.project.tracks
    assert [voice.name, instrument.name] == list(STEM_TRACKS) and song.mute
    assert not w.stems.bar.isVisibleTo(w)
    for track, name in zip((voice, instrument), STEM_FILES, strict=True):
        (c,) = track.clips
        assert (c.start, c.length, c.source_offset, c.gain) == (24_000, 30_000, 0, 0.5)
        assert Path(w.project.sources[c.source_id].path).name == name
    assert not list((tmp_path / "stems").glob("*.input.npy"))  # the worker's copy is gone

    w.undo_stack.undo()
    assert len(w.project.tracks) == 1 and not song.mute
    w.stems.separate_selected()  # the same span again: from the stems folder, no process
    assert not w.stems.working and len(w.project.tracks) == 3
    assert w.statusBar().currentMessage() == stems_ui.REUSED  # and it says so


def test_a_failed_separation_says_why_and_changes_nothing(window, monkeypatch) -> None:
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    monkeypatch.setenv("FAKE_STEMS", "fail")
    window.stems.separate_selected()
    wait_done(window)
    assert len(window.project.tracks) == 1 and "modelo quebrado" in told[0]


def test_cancel_stops_the_process(window, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_STEMS", "hang")
    window.stems.separate_selected()
    assert window.stems.working
    window.stems.cancel()
    assert not window.stems.working and not window.stems.bar.isVisibleTo(window)
    assert len(window.project.tracks) == 1


def test_without_the_package_the_menu_explains_how_to_install(window, monkeypatch) -> None:
    told = []
    monkeypatch.setattr(stems_ui, "available", lambda: False)
    monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[2]))
    window.stems.separate_selected()
    assert not window.stems.working and 'pip install -e ".[stems]"' in told[0]


def test_stems_come_back_at_the_project_rate_and_shape() -> None:
    t = np.arange(MODEL_RATE) / MODEL_RATE
    stem = np.stack([np.sin(2 * np.pi * 440 * t)] * 2, axis=1).astype(np.float32)
    for channels in (1, 2):
        like = np.zeros((channels, 48_000), np.float32)
        out = _back(stem, like, 48_000)
        assert out.shape == like.shape and out.dtype == np.float32
        assert abs(np.sqrt(np.mean(out[:, 1000:-1000] ** 2)) - np.sqrt(0.5)) < 0.01


def test_the_worker_is_told_when_the_transport_plays(window, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_STEMS", "hang")
    window.stems.separate_selected()
    sent = []
    window.stems.process.write = sent.append  # what goes to the worker's stdin
    for playing in (False, True, True, False):
        window.stems.set_playing(playing)
    assert sent == [b"stop\n", b"play\n", b"stop\n"]


def test_threads_follow_play_and_stop() -> None:
    torch = pytest.importorskip("torch")
    from dawvas.stems.worker import IDLE_THREADS, PLAYING_THREADS, Threads

    before = torch.get_num_threads()
    threads = Threads()
    threads.follow(iter(["play\n"]))
    deadline = time.monotonic() + 5
    while threads.wanted != PLAYING_THREADS:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    threads.apply()
    assert torch.get_num_threads() == PLAYING_THREADS
    threads.wanted = IDLE_THREADS
    threads.apply()
    assert torch.get_num_threads() == IDLE_THREADS
    torch.set_num_threads(before)
