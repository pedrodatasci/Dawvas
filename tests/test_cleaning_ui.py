import time

import numpy as np
from PySide6.QtWidgets import QApplication

from dawvas.audio.engine import AudioEngine
from dawvas.audio.snapshot import build_snapshot
from dawvas.fx.chain import EffectBank, default_params
from dawvas.model.commands import set_param
from dawvas.model.pedals import add_pedal, cleaner_of, move_pedal, set_pedal_params
from dawvas.model.project import Clip, Project, Track
from dawvas.ui.cleaning import CleanPool
from dawvas.ui.export_dialog import export_plan
from voice_take import RATE, voice_take


def wait_idle(pool: CleanPool, timeout: float = 30.0) -> None:
    """Real sleeps: QTest.qWait keeps the GIL and starves the worker thread."""
    end = time.monotonic() + timeout
    while pool.working:
        assert time.monotonic() < end, "cleaning timeout"
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def close(w) -> None:
    """Closes a test window without the "save changes?" question."""
    w.undo_stack.setClean()
    w.close()


def project_with_voice() -> tuple[Project, Track, dict]:
    p = Project()
    p.add_source("/voz.wav")
    arrays = {"s1": voice_take()["mix"]}
    track = Track("voz", [Clip("s1", 0, arrays["s1"].shape[1])])
    p.tracks = [track]
    return p, track, arrays


def test_cleaner_is_first_alone_and_does_not_move() -> None:
    p, track, _ = project_with_voice()
    for kind in ("drive", "voice_clean", "delay"):
        add_pedal(track, kind, default_params(kind)).redo(p)
    assert [s.kind for s in track.fx] == ["voice_clean", "drive", "delay"]
    assert add_pedal(track, "voice_clean", {}) is None  # one per track
    assert move_pedal(track, track.fx[0], 2) is None
    move = move_pedal(track, track.fx[2], 0)  # lands right after the cleaner
    move.redo(p)
    assert [s.kind for s in track.fx] == ["voice_clean", "delay", "drive"]
    assert EffectBank(RATE).chain(track, 120.0).effects[0].kind == "delay"  # not a live effect


def test_pool_cleans_caches_and_keeps_playing_the_old_result(qapp, tmp_path) -> None:
    p, track, arrays = project_with_voice()
    pool = CleanPool(tmp_path, RATE)
    pool.update(p, arrays)
    assert not pool.working and pool.sources_for(track, arrays) is arrays  # no cleaner yet

    add_pedal(track, "voice_clean", default_params("voice_clean")).redo(p)
    slot = cleaner_of(track)
    pool.update(p, arrays)
    assert pool.busy(slot) == 0.0
    wait_idle(pool)
    first = pool.sources_for(track, arrays)["s1"]
    assert first is not arrays["s1"] and first.shape == arrays["s1"].shape
    assert pool.waveform(track, "s1")[0] is first
    assert len(list((tmp_path / "clean").glob("*.npy"))) == 1

    set_pedal_params(slot, {"noise": 30.0}).redo(p)
    pool.update(p, arrays)
    assert pool.working and pool.sources_for(track, arrays)["s1"] is first  # still plays
    wait_idle(pool)
    assert not np.array_equal(pool.sources_for(track, arrays)["s1"], first)

    set_param(slot, "bypass", True).redo(p)
    pool.update(p, arrays)
    assert pool.sources_for(track, arrays) is arrays and pool.waveform(track, "s1") is None

    again = CleanPool(tmp_path, RATE)  # e.g. the project reopened: straight from the cache
    set_param(slot, "bypass", False).redo(p)
    again.update(p, arrays)
    wait_idle(again, timeout=5)
    assert len(list((tmp_path / "clean").glob("*.npy"))) == 2  # not processed again
    assert again.sources_for(track, arrays)["s1"].shape == arrays["s1"].shape


def test_snapshot_and_export_play_the_cleaned_copy(qapp, tmp_path) -> None:
    p, track, arrays = project_with_voice()
    add_pedal(track, "voice_clean", default_params("voice_clean")).redo(p)
    pool = CleanPool(tmp_path, RATE)
    pool.update(p, arrays)
    wait_idle(pool)
    cleaned = pool.results[(track.fx[0], "s1")][1]
    snap = build_snapshot(p, arrays, track_sources=lambda t: pool.sources_for(t, arrays))
    assert snap.tracks[0].clips[0].source is cleaned
    plan = export_plan(p, arrays, tmp_path / "mix.wav", stems=True,
                       track_sources=lambda t: pool.sources_for(t, arrays))  # fmt: skip
    assert all(s.tracks[0].clips[0].source is cleaned for s, _ in plan)


def test_window_rack_adds_the_cleaner_and_the_track_plays_it(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    w = MainWindow(AudioEngine())
    w.cleaner.folder = tmp_path / "clean"
    _, track, arrays = project_with_voice()
    w.project.add_source("/voz.wav")
    w.pool.arrays["s1"] = arrays["s1"]
    w.pool._paths["s1"] = "/voz.wav"  # as if decoded
    w.project.tracks.append(track)
    w._changed()
    w.rack._add("drive")
    w.rack._add("voice_clean")
    assert [s.kind for s in track.fx] == ["voice_clean", "drive"]
    assert [p.slot.kind for p in w.rack.pedals] == ["voice_clean", "drive"]
    assert not w.rack.offline_actions["voice_clean"].isEnabled()
    assert w.rack.offline_actions["tuner"].isEnabled()
    assert w.rack.pedals[0].busy == 0.0
    wait_idle(w.cleaner)
    assert w.rack.pedals[0].busy is None
    played = w.engine.snapshot.tracks[0].clips[0].source
    assert played is w.cleaner.results[(track.fx[0], "s1")][1]
    assert w.rack.pedals[0].switch_button.text() == "ouvir: limpo"
    close(w)
    w.rack.pedals[0].switch_button.click()
    assert track.fx[0].params["listen"] == 1.0 and w.cleaner.working
    w.undo_stack.undo()
    w.undo_stack.setClean()
    w.close()


def test_window_rack_adds_the_guitar_cleaner(qapp, tmp_path, monkeypatch):
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow
    from guitar_take import guitar_take

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    w = MainWindow(AudioEngine())
    w.cleaner.folder = tmp_path / "clean"
    take = guitar_take()["mix"]
    w.project.add_source("/violao.wav")
    w.pool.arrays["s1"] = take
    w.pool._paths["s1"] = "/violao.wav"  # as if decoded
    w.project.tracks.append(Track("violão", [Clip("s1", 0, take.shape[1])]))
    w._changed()
    w.rack._add("guitar_clean")
    track = w.project.tracks[0]
    assert [s.kind for s in track.fx] == ["guitar_clean"]
    actions = w.rack.offline_actions
    assert not actions["voice_clean"].isEnabled() and not actions["guitar_clean"].isEnabled()
    wait_idle(w.cleaner)
    played = w.engine.snapshot.tracks[0].clips[0].source
    assert played is w.cleaner.results[(track.fx[0], "s1")][1]
    assert w.rack.pedals[0].switch_button.text() == "ouvir: limpo"
    close(w)


def test_cleaner_then_tuner_run_in_stages_and_the_tuner_reuses_the_cleaning(
    qapp, tmp_path, monkeypatch
):
    p, track, arrays = project_with_voice()
    add_pedal(track, "voice_clean", default_params("voice_clean")).redo(p)
    pool = CleanPool(tmp_path, RATE)
    pool.update(p, arrays)
    wait_idle(pool)
    cleaned = pool.sources_for(track, arrays)["s1"]

    tuning = {"key": 7.0, "ref": 20.0}  # the band 20 cents sharp: the G3 voice moves up
    add_pedal(track, "tuner", {**default_params("tuner"), **tuning}).redo(p)
    tuner = track.fx[1]
    pool.update(p, arrays)
    assert pool.busy(tuner) == 0.0 and pool.sources_for(track, arrays)["s1"] is cleaned
    wait_idle(pool)
    tuned = pool.sources_for(track, arrays)["s1"]
    assert not np.array_equal(tuned, cleaned)
    files = lambda: sorted((tmp_path / "clean").glob("*.npy"))  # noqa: E731
    assert len(files()) == 2  # the cleaned stage, then the tuned one

    from dawvas.clean.voice import VoiceClean

    runs = []
    clean = VoiceClean.process
    monkeypatch.setattr(VoiceClean, "process", lambda *a: runs.append(1) or clean(*a))
    set_pedal_params(tuner, {"amount": 0.5}).redo(p)
    pool.update(p, arrays)
    wait_idle(pool)
    assert len(files()) == 3 and not runs  # only the tuner ran again

    set_param(tuner, "bypass", True).redo(p)  # back to only cleaned: from the cache
    pool.update(p, arrays)
    wait_idle(pool, timeout=5)
    np.testing.assert_array_equal(pool.sources_for(track, arrays)["s1"], cleaned)
