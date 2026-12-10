import numpy as np
import pytest

from dawvas.audio.engine import AudioEngine
from dawvas.audio.metronome import Click

RATE = 48000


def starts(x: np.ndarray) -> list[int]:
    """Frames where a click begins (silence before it)."""
    loud = np.abs(x) > 1e-4
    return [i for i in np.flatnonzero(loud) if i == 0 or not loud[max(0, i - 200) : i].any()]


def test_clicks_fall_on_the_beats_and_beat_one_is_accented() -> None:
    click = Click.make(RATE, 100.0, 3, 0.0)  # 28800 frames per beat
    out = np.zeros((2, 4 * RATE), np.float32)
    click.add(out, 0)
    beats = starts(out[0])
    assert len(beats) == 7 and all(abs(b - k * 28800) <= 1 for k, b in enumerate(beats))
    level = [np.abs(out[0, b : b + 1000]).max() for b in beats]
    assert level[0] > 1.4 * level[1] and level[3] > 1.4 * level[2]  # beats 1 and 4: new bars
    assert np.array_equal(out[0], out[1])


@pytest.mark.parametrize("block", [64, 1000, 1024])
def test_blocks_equal_one_go(block: int) -> None:
    click = Click.make(RATE, 137.0, 4, -6.0)  # beats don't land on whole frames
    whole = np.zeros((2, 3 * RATE), np.float32)
    click.add(whole, 0)
    parts = np.zeros_like(whole)
    for pos in range(0, whole.shape[1], block):
        click.add(parts[:, pos : pos + block], pos)
    assert np.array_equal(whole, parts)


def test_volume() -> None:
    loud, soft = (np.zeros((2, 4000), np.float32) for _ in range(2))
    Click.make(RATE, 120.0, 4, 0.0).add(loud, 0)
    Click.make(RATE, 120.0, 4, -20.0).add(soft, 0)
    assert np.allclose(soft, loud * 0.1, atol=1e-6)
    assert np.abs(loud).max() <= 0.5


def test_engine_clicks_live_and_keeps_playing_with_nothing_to_play() -> None:
    engine = AudioEngine(blocksize=1024)
    engine.set_click(Click.make(RATE, 120.0, 4, 0.0))
    engine.play()
    out = np.zeros((RATE, 2), np.float32)
    for pos in range(0, RATE, 1024):
        n = min(1024, RATE - pos)
        engine.process(out[pos : pos + n], n)
    assert engine.playing and engine.position == RATE
    assert len(starts(out[:, 0])) == 2  # 0 s and 0.5 s
    engine.set_click(None)
    engine.process(np.zeros((1024, 2), np.float32), 1024)
    assert not engine.playing  # the empty project ends again


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings

    from dawvas.ui import metronome, project_files
    from dawvas.ui.main_window import MainWindow

    ini = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(metronome, "settings", lambda: ini)
    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    w = MainWindow(AudioEngine())
    yield w, ini
    w.close()


def test_toggle_and_tempo_follow_the_project(window) -> None:
    w, ini = window
    assert w.engine._click is None
    w.metronome.action.trigger()
    assert ini.value("metronome/on", type=bool)
    click = w.engine._click
    assert click is not None and click.beat == 60 / 120 * w.project.rate
    w.transport.bpm.setValue(90.0)  # an undoable project change
    assert w.engine._click.beat == 60 / 90 * w.project.rate
    w.undo_stack.undo()
    assert w.engine._click.beat == 60 / 120 * w.project.rate
    w.metronome.volume.setValue(-20)
    assert ini.value("metronome/volume_db", type=float) == -20.0
    full = Click.make(RATE, 120.0, 4, 0.0).accent
    assert np.allclose(w.engine._click.accent, full * 0.1, atol=1e-6)
    w.metronome.action.trigger()
    assert w.engine._click is None
