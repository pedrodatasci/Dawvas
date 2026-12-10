import shutil

import numpy as np
import pytest
from pedalboard.io import AudioFile

from dawvas.audio.engine import AudioEngine
from dawvas.model.commands import set_param
from dawvas.model.edit import split_clips, state_of
from dawvas.model.project import Track
from dawvas.model.serialization import to_dict
from dawvas.ui import project_files
from dawvas.ui.main_window import MainWindow


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "untitled.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    w = MainWindow(AudioEngine())
    w.pool.cache_dir = tmp_path / "cache"
    yield w
    w.undo_stack.setClean()
    w.files.recovered = False
    w.close()


def wav(path, seconds: float = 1.0):
    data = (0.3 * np.sin(np.linspace(0, 900, int(48000 * seconds)))).astype(np.float32)[None]
    with AudioFile(str(path), "w", 48000, 1) as f:
        f.write(data)
    return path


def wait_loaded(qapp, w) -> None:
    from PySide6.QtTest import QTest

    for _ in range(200):
        if all(s.id in w.pool.arrays for s in w.project.sources.values()):
            return
        QTest.qWait(20)
    raise AssertionError("decode timeout")


def state(w) -> str:
    return str(to_dict(w.project, w.files.path.parent if w.files.path else w.pool.cache_dir))


def test_save_close_open_is_identical(qapp, window, tmp_path) -> None:
    w = window
    w.files.add_files([str(wav(tmp_path / "a.wav"))], 0, 0)
    wait_loaded(qapp, w)
    w.push(split_clips(w.project, w.project.tracks[0].clips, 20_000))
    w.set_loop_region(1000, 30_000)
    w.files.path = tmp_path / "song.dawvas"
    assert w.files.modified and w.windowTitle().startswith("*")
    assert w.files.save() and not w.files.modified
    before, ui = state(w), w.ui_state()

    w.files.new()
    assert w.project.tracks == [] and w.timeline.view.loop is None
    assert w.files.open(tmp_path / "song.dawvas")
    wait_loaded(qapp, w)
    assert state(w) == before and w.ui_state()["loop"] == ui["loop"] == [1000, 30_000]
    assert w.timeline.view.loop_on and w.windowTitle() == "song — Dawvas"
    assert w.undo_stack.count() == 0


def test_missing_file_is_red_and_can_be_relinked(qapp, window, tmp_path) -> None:
    w = window
    w.files.add_files([str(wav(tmp_path / "a.wav"))], 0, 0)
    wait_loaded(qapp, w)
    w.files.path = tmp_path / "song.dawvas"
    w.files.save()
    shutil.move(tmp_path / "a.wav", tmp_path / "moved.wav")
    w.files.open(tmp_path / "song.dawvas")
    assert w.pool.missing == {"s1"}
    clip = w.project.tracks[0].clips[0]
    assert "não encontrado" in w.timeline.canvas._look(clip, state_of(clip)).label
    w.timeline.canvas.selected = {clip}
    assert w.clips._missing_source() is w.project.sources["s1"]
    # what "Localizar arquivo..." pushes once the file dialog returns:
    w.push(set_param(w.project.sources["s1"], "path", str(tmp_path / "moved.wav")))
    wait_loaded(qapp, w)
    assert not w.pool.missing and w.engine.snapshot.tracks


def test_autosave_and_recovery(qapp, window, tmp_path, monkeypatch) -> None:
    w = window
    w.files.add_files([str(wav(tmp_path / "a.wav"))], 0, 0)
    wait_loaded(qapp, w)
    w.files.path = tmp_path / "song.dawvas"
    w.files.save()
    w.push(split_clips(w.project, w.project.tracks[0].clips, 20_000))
    w.files.autosave()
    auto = tmp_path / "song.autosave.dawvas"
    assert auto.is_file()
    w.undo_stack.setClean()  # "crash": the project file still has one clip
    monkeypatch.setattr(project_files.ProjectFiles, "_ask_recover", lambda self: True)
    w.files.open(tmp_path / "song.dawvas")
    assert len(w.project.tracks[0].clips) == 2 and w.files.recovered
    assert w.windowTitle().startswith("*")
    w.files.save()
    assert not auto.exists() and not w.files.modified


def test_meters_rise_and_fall(qapp, window) -> None:
    w = window
    w.project.tracks.append(Track("t"))
    w._changed()
    peaks = w.engine.snapshot.peaks
    peaks[:] = [0.5, 1.0]
    w._tick()
    assert w.timeline.headers.headers[0].level.db == pytest.approx(-6.02, abs=0.01)
    assert w.transport.master.level.db == pytest.approx(0.0)
    assert peaks.tolist() == [0.0, 0.0]  # read and zeroed
    w._tick()
    assert w.transport.master.level.db == pytest.approx(-20 / 30)  # falls 20 dB/s
