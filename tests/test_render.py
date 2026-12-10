import numpy as np
import pytest
from pedalboard.io import AudioFile

from dawvas.audio.engine import FADE, AudioEngine
from dawvas.audio.mixer import CEILING_DB, Mixer, MixSnapshot, PlayClip, PlayTrack
from dawvas.audio.render import RenderCancelled, export, render
from dawvas.audio.snapshot import build_snapshot
from dawvas.fx.chain import EffectBank, default_params
from dawvas.model.project import Clip, FxSlot, Project, Track
from dawvas.ui.export_dialog import export_plan, safe_name

RATE = 48000
CEILING = 10 ** (CEILING_DB / 20)


def loud_project() -> tuple[Project, dict]:
    """Two tracks that sum well above 0 dBFS, so the limiter really works."""
    rng = np.random.default_rng(5)
    t = np.arange(RATE * 2) / RATE
    sources = {
        "s1": (1.2 * np.sin(2 * np.pi * 110 * t)).astype(np.float32)[None],
        "s2": rng.uniform(-0.6, 0.6, (2, RATE)).astype(np.float32),
    }
    p = Project()
    for sid, data in sources.items():
        p.add_source(f"/{sid}.wav").frames = data.shape[1]
    p.tracks = [
        Track("seno", [Clip("s1", 0, RATE * 2, fade_out=4800)], volume_db=3.0),
        Track("ruído", [Clip("s2", 12_345, RATE, gain=1.5)], pan=-0.5),
    ]
    return p, sources


def test_offline_render_equals_what_the_callback_plays() -> None:
    p, sources = loud_project()
    total = p.length
    engine = AudioEngine(blocksize=1024)
    engine.set_snapshot(build_snapshot(p, sources))
    engine.play()
    blocks = []
    while engine.position < total:
        out = np.zeros((1024, 2), np.float32)
        engine.process(out, 1024)
        blocks.append(out.T.copy())
    live = np.concatenate(blocks, axis=1)[:, :total]
    offline = render(build_snapshot(p, sources), 0, total, RATE)
    assert np.abs(offline).max() <= CEILING + 1e-6  # the limiter did its job...
    np.testing.assert_array_equal(live[:, FADE:], offline[:, FADE:])  # ...identically


def test_meters_catch_track_and_master_peaks() -> None:
    src = np.full((1, 100), 0.5, np.float32)
    snap = MixSnapshot(
        (PlayTrack.of([PlayClip(src, 0, 0, 100)], 0.5, 0.25, meter=1),),
        peaks=np.zeros(3, np.float32),
    )
    Mixer(64).render(snap, 0, 64)
    assert snap.peaks.tolist() == [0.0, 0.25, 0.25]  # row 1 and master, post-fader


@pytest.mark.parametrize("ext", [".wav", ".flac", ".mp3"])
def test_export_writes_the_file(tmp_path, ext: str) -> None:
    p, sources = loud_project()
    path = tmp_path / f"mix{ext}"
    export(build_snapshot(p, sources), path, 1000, 1000 + RATE, RATE)
    with AudioFile(str(path)) as f:
        assert (f.samplerate, f.num_channels) == (RATE, 2)
        data = f.read(f.frames)
    expected = render(build_snapshot(p, sources), 1000, 1000 + RATE, RATE)
    if ext == ".mp3":
        assert abs(data.shape[1] - RATE) < 2400  # encoder padding
    else:
        assert data.shape[1] == RATE
        assert np.abs(data - expected).max() < 2e-7  # 24-bit
    assert list(tmp_path.iterdir()) == [path]


def test_cancelled_export_leaves_nothing(tmp_path) -> None:
    p, sources = loud_project()

    def cancel(done: float) -> None:
        if done > 0.3:
            raise RenderCancelled

    with pytest.raises(RenderCancelled):
        export(build_snapshot(p, sources), tmp_path / "x.wav", 0, p.length, RATE, cancel)
    assert list(tmp_path.iterdir()) == []


def test_stems_plan_one_file_per_track_without_limiter(tmp_path) -> None:
    p, sources = loud_project()
    p.tracks[1].mute = True  # stems ignore mute
    p.tracks.append(Track("sem áudio"))
    plan = export_plan(p, sources, tmp_path / "song.wav", stems=True)
    assert [path.name for _, path in plan] == [
        "song.wav", "song - 01 seno.wav", "song - 02 ruído.wav",
    ]  # fmt: skip
    assert plan[0][0].limiter and not plan[1][0].limiter
    assert len(plan[0][0].tracks) == 1 and len(plan[2][0].tracks) == 1
    assert safe_name('a/b:c*?"') == "a_b_c___"


def test_relinked_shorter_file_is_clamped() -> None:
    p = Project()
    p.add_source("/a.wav")
    p.tracks = [Track("t", [Clip("s1", 0, 1000, source_offset=500)])]
    snap = build_snapshot(p, {"s1": np.ones((1, 800), np.float32)})
    assert snap.tracks[0].clips[0].length == 300
    Mixer(1024).render(snap, 0, 1024)  # no shape error


def test_offline_render_with_pedals_equals_playback_and_keeps_the_tail() -> None:
    p, sources = loud_project()
    for track in p.tracks:
        track.fx = [FxSlot(k, default_params(k)) for k in ("drive", "delay", "reverb")]
    live_snap = build_snapshot(p, sources, EffectBank(RATE))
    total = p.length + live_snap.tail
    assert live_snap.tail > RATE  # delay + reverb ring on after the last clip
    engine = AudioEngine(blocksize=1024)
    engine.set_snapshot(live_snap)
    engine.play()
    blocks = []
    while engine.position < total:
        out = np.zeros((1024, 2), np.float32)
        engine.process(out, 1024)
        blocks.append(out.T.copy())
    live = np.concatenate(blocks, axis=1)[:, :total]
    offline = render(build_snapshot(p, sources, EffectBank(RATE)), 0, total, RATE)
    np.testing.assert_array_equal(live[:, FADE:], offline[:, FADE:])
    assert np.abs(offline[:, p.length : p.length + RATE // 2]).max() > 1e-3  # the tail is there
