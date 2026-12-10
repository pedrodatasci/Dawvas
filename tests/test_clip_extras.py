import numpy as np
import pytest
from pedalboard.io import AudioFile
from PySide6.QtTest import QTest

from dawvas.audio.engine import AudioEngine
from dawvas.audio.peaks import build_peaks
from dawvas.model import serialization
from dawvas.model.clip_props import NORMALIZE_DB, color_clips, normalize_clips, rename_clips
from dawvas.model.edit import CLIP_GAIN_DB, split_clips, state_of
from dawvas.model.project import Clip, Project, Track
from dawvas.ui import clip_extras
from dawvas.ui.timeline.clip_paint import CLIP_COLORS

RATE = 48000


def test_rename_and_color_undo_and_survive_split_and_save(tmp_path) -> None:
    project = Project()
    source = project.add_source(str(tmp_path / "a.wav"))
    clip = Clip(source.id, 0, 1000)
    project.tracks.append(Track("t", [clip]))
    rename = rename_clips([clip], "  refrão ")
    rename.redo(project)
    color_clips([clip], "green").redo(project)
    assert (clip.name, clip.color) == ("refrão", "green")
    assert rename_clips([clip], "refrão") is None  # nothing changes
    split_clips(project, [clip], 400).redo(project)
    right = project.tracks[0].clips[1]
    assert (right.name, right.color, right.source_offset) == ("refrão", "green", 400)
    serialization.save(project, tmp_path / "p.dawvas")
    loaded, _ = serialization.load(tmp_path / "p.dawvas")
    assert [(c.name, c.color) for c in loaded.tracks[0].clips] == [("refrão", "green")] * 2
    rename.undo(project)
    assert clip.name == ""


def test_normalize_each_clip_to_minus_one_db() -> None:
    loud, quiet = Clip("s1", 0, 10, gain=0.5), Clip("s1", 20, 10)
    command = normalize_clips({loud: 0.5, quiet: 0.1})
    command.redo(Project())
    assert 20 * np.log10(0.5 * loud.gain) == pytest.approx(NORMALIZE_DB)
    assert 20 * np.log10(0.1 * quiet.gain) == pytest.approx(NORMALIZE_DB)
    command.undo(Project())
    assert (loud.gain, quiet.gain) == (0.5, 1.0)
    whisper = Clip("s1", 0, 10)
    normalize_clips({whisper: 0.001}).redo(Project())
    assert 20 * np.log10(whisper.gain) == pytest.approx(CLIP_GAIN_DB[1])  # at most +24 dB
    silent = Clip("s1", 0, 10)
    assert normalize_clips({silent: 0.0}) is None  # silence stays as it is


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    monkeypatch.setattr("dawvas.ui.main_window.CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(clip_extras, "reversed_dir", lambda: tmp_path / "reversed")
    w = MainWindow(AudioEngine())
    w.pool.cache_dir = tmp_path / "cache"
    audio = np.linspace(-0.2, 0.4, RATE, dtype=np.float32)[None]  # a ramp: easy to check
    path = tmp_path / "rampa.wav"
    with AudioFile(str(path), "w", RATE, 1, bit_depth=32) as f:
        f.write(audio)
    source = w.project.add_source(str(path))
    w.pool.arrays[source.id] = audio
    w.pool._paths[source.id] = source.path  # as if decoded
    w.pool.peaks[source.id] = build_peaks(audio)
    source.frames = audio.shape[1]
    clip = Clip(source.id, start=1000, length=RATE // 2, source_offset=RATE // 4)
    w.project.tracks.append(Track("violão", [clip]))
    w._changed()
    w.timeline.canvas.selected = {clip}
    yield w, clip, audio
    w.pool.cancel_all()


def test_normalize_from_the_menu(window) -> None:
    w, clip, audio = window
    w.clip_extras.refresh()
    assert w.clip_extras.normalize.isEnabled()
    w.clip_extras.normalize.trigger()
    region = audio[:, RATE // 4 : RATE // 4 + RATE // 2]
    assert 20 * np.log10(np.abs(region).max() * clip.gain) == pytest.approx(NORMALIZE_DB)
    w.undo_stack.undo()
    assert clip.gain == 1.0


def test_reverse_plays_backwards_and_undo_brings_it_back(window) -> None:
    w, clip, audio = window
    old_source = clip.source_id
    w.clip_extras.reverse.trigger()
    assert clip.source_id != old_source and clip.source_offset == 0
    new = w.project.sources[clip.source_id]
    assert new.name == "rampa invertido.wav" and new.frames == clip.length
    with AudioFile(new.path) as f:
        written = f.read(f.frames)
    region = audio[:, RATE // 4 : RATE // 4 + RATE // 2]
    assert np.array_equal(written, region[:, ::-1])
    for _ in range(200):  # the pool decodes it like any import
        if clip.source_id in w.pool.arrays:
            break
        QTest.qWait(20)
    assert np.allclose(w.pool.arrays[clip.source_id], region[:, ::-1], atol=1e-6)
    w.clip_extras.reverse.trigger()  # back again: a file named like the original
    assert w.project.sources[clip.source_id].name == "rampa.wav"
    w.undo_stack.undo()
    w.undo_stack.undo()
    assert (clip.source_id, clip.source_offset) == (old_source, RATE // 4)


def test_color_and_rename_from_the_menu(window, monkeypatch) -> None:
    w, clip, _ = window
    names = [a.text() for a in w.clip_extras.colors.actions()]
    assert names[0] == "Cinza (padrão)" and "Verde" in names
    w.clip_extras.colors.actions()[names.index("Verde")].trigger()
    assert clip.color == "green"
    monkeypatch.setattr(
        clip_extras.QInputDialog, "getText", staticmethod(lambda *a, **k: ("intro", True))
    )
    w.clip_extras.rename.trigger()
    assert clip.name == "intro"
    w.timeline.canvas.selected = set()
    look = w.timeline.canvas._look(clip, state_of(clip))
    assert look.label == "intro" and look.body == CLIP_COLORS["green"][1]
