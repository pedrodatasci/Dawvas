import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from dawvas.audio.engine import AudioEngine
from dawvas.audio.render import render
from dawvas.audio.snapshot import build_snapshot
from dawvas.fx.chain import EffectBank, default_params
from dawvas.model import serialization
from dawvas.model.freeze import FreezeTrack, freeze, span, unfreeze
from dawvas.model.project import Clip, FxSlot, Project, Track
from dawvas.ui import freezer as freezer_ui

RATE = 48000


def test_freeze_puts_the_real_clips_and_pedals_aside_and_unfreeze_brings_them_back() -> None:
    p = Project()
    a, b = p.add_source("/a.wav"), p.add_source("/b.wav")
    clips = [Clip(a.id, 1000, 500), Clip(b.id, 3000, 800)]
    fx = [FxSlot("delay", default_params("delay"))]
    track = Track("violão", list(clips), fx=list(fx))
    p.tracks = [track]
    assert span(track) == (1000, 3800)
    rendered = p.add_source("/frozen.wav")
    rendered.frames = 5000
    command = freeze(p, track, rendered, 900)
    command.redo(p)
    (only,) = track.clips
    assert (only.source_id, only.start, only.length) == (rendered.id, 900, 5000)
    assert track.fx == [] and track.frozen.clips == clips and track.frozen.fx == fx
    assert freeze(p, track, rendered, 0) is None  # already frozen

    back = unfreeze(p, track)
    back.redo(p)
    assert track.clips == clips and track.fx == fx and track.frozen is None
    back.undo(p)
    assert track.clips == [only] and track.frozen.clips == clips
    command = FreezeTrack(Track("x"), Clip("s9", 0, 1))
    assert unfreeze(p, Track("x")) is None and span(Track("x")) is None


def test_a_frozen_track_is_saved_and_opened_with_what_it_hides(tmp_path) -> None:
    p = Project()
    a = p.add_source(str(tmp_path / "a.wav"))
    track = Track("voz", [Clip(a.id, 0, 100)], fx=[FxSlot("reverb", {"mix": 0.5})])
    p.tracks = [track]
    rendered = p.add_source(str(tmp_path / "voz congelada.wav"))
    rendered.frames = 200
    freeze(p, track, rendered, 0).redo(p)
    serialization.save(p, tmp_path / "song.dawvas")
    loaded, _ = serialization.load(tmp_path / "song.dawvas")
    (t,) = loaded.tracks
    assert t.frozen is not None and t.fx == [] and t.clips[0].source_id == rendered.id
    assert t.frozen.clips[0].length == 100 and t.frozen.fx[0].params == {"mix": 0.5}


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(freezer_ui, "frozen_dir", lambda: tmp_path / "frozen")
    w = MainWindow(AudioEngine())
    w.pool.cache_dir = tmp_path / "cache"
    t = np.arange(RATE) / RATE
    audio = (0.6 * np.sin(2 * np.pi * 220 * t) * np.exp(-3 * t)).astype(np.float32)[None]
    source = w.project.add_source(str(tmp_path / "violao.wav"))
    w.pool.arrays[source.id] = audio
    w.pool._paths[source.id] = source.path  # as if decoded
    source.frames = audio.shape[1]
    clip = Clip(source.id, start=RATE // 2, length=RATE)
    loud = FxSlot("twin_drive", {**default_params("twin_drive"), "a_level": 6.0})  # past 0 dBFS
    echo = FxSlot("delay", {**default_params("delay"), "time": 300.0, "mix": 0.6})
    track = Track("violão", [clip], volume_db=-6.0, pan=0.4, fx=[loud, echo])
    w.project.tracks.append(track)
    w._changed()
    w.select_track(track)
    yield w
    w.freezer.wait()
    w.undo_stack.setClean()
    w.close()


def wait_for(condition, timeout: float = 30.0) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timeout"
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def mix(w) -> np.ndarray:
    snapshot = build_snapshot(
        w.project, w.pool.arrays, EffectBank(RATE), track_sources=w.sources_for
    )
    return render(snapshot, 0, 4 * RATE, RATE)


def test_freezing_sounds_the_same_and_plays_no_pedals(window) -> None:
    w = window
    (track,) = w.project.tracks
    before = mix(w)
    w.freezer.refresh()
    assert w.freezer.freeze_action.isEnabled() and not w.freezer.unfreeze_action.isEnabled()
    w.freezer.freeze_selected()
    assert w.freezer.working
    wait_for(lambda: not w.freezer.working)
    (frozen,) = track.clips
    path = Path(w.project.sources[frozen.source_id].path)
    assert path.is_file() and path.name == "violão congelada.wav" and track.fx == []
    wait_for(lambda: frozen.source_id in w.pool.arrays)
    assert np.abs(w.pool.arrays[frozen.source_id]).max() > 1.0  # pre-fader, not clipped
    after = mix(w)
    np.testing.assert_allclose(after, before, atol=1e-5)  # volume and pan still apply
    assert "congelada" in w.rack.title.text() and not w.rack.add_button.isEnabled()
    w.freezer.refresh()
    assert w.freezer.unfreeze_action.isEnabled() and not w.freezer.freeze_action.isEnabled()

    w.freezer.unfreeze_selected()
    assert len(track.fx) == 2 and track.frozen is None
    w.undo_stack.undo()  # back to frozen
    assert track.frozen is not None
    w.undo_stack.undo()  # and before the freeze
    assert len(track.fx) == 2 and track.frozen is None and track.clips[0].length == RATE


def test_a_track_edited_while_it_renders_is_not_frozen(window) -> None:
    w = window
    (track,) = w.project.tracks
    w.freezer.freeze_selected()
    track.fx[1].params["mix"] = 0.1  # a knob turned meanwhile (the command is not needed)
    wait_for(lambda: not w.freezer.working)
    assert track.frozen is None and len(track.fx) == 2
    assert "descartado" in w.statusBar().currentMessage()
