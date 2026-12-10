import random

import numpy as np
import pytest

from dawvas.audio.mixer import Mixer, MixSnapshot, PlayClip, PlayTrack
from dawvas.audio.snapshot import MICRO_FADE, build_snapshot, pan_gains
from dawvas.model.commands import move_clips
from dawvas.model.edit import split_clips
from dawvas.model.project import Clip, Project, Track

RATE = 48000


def render(snapshot: MixSnapshot, total: int, block: int) -> np.ndarray:
    mixer = Mixer(block)
    out = np.zeros((2, total), np.float32)
    for pos in range(0, total, block):
        n = min(block, total - pos)
        out[:, pos : pos + n] = mixer.render(snapshot, pos, n)
    return out


def dc_clip(**kw) -> MixSnapshot:
    src = np.ones((1, 5000), np.float32)
    return MixSnapshot((PlayTrack.of([PlayClip(src, 100, 0, 4000, **kw)]),))


def test_fades_rise_and_fall_with_equal_power_shape() -> None:
    out = render(dc_clip(gain=0.5, fade_in=1000, fade_out=500), 4200, 4200)[0]
    clip = out[100:4100]
    assert np.all(np.diff(clip[:1000]) > 0) and np.all(np.diff(clip[-500:]) < 0)
    assert clip[0] < 0.001 and clip[-1] < 0.002
    assert clip[1000:3500] == pytest.approx(0.5)
    assert clip[499] == pytest.approx(0.5 * np.sin(np.pi / 4), abs=1e-3)  # half way: -3 dB


@pytest.mark.parametrize("block", [1, 7, 64, 333, 1024])
def test_fades_in_blocks_equal_one_go(block: int) -> None:
    snap = dc_clip(gain=1.7, fade_in=777, fade_out=1500)
    np.testing.assert_array_equal(render(snap, 4300, block), render(snap, 4300, 4300))


def test_overlapping_fades_multiply() -> None:
    out = render(dc_clip(fade_in=4000, fade_out=4000), 4200, 256)[0, 100:4100]
    assert out.max() < 0.51  # sin * sin peaks at 0.5 in the middle


def noise_project(clips: list[Clip]) -> tuple[Project, dict]:
    rng = np.random.default_rng(1)
    sources = {"s1": rng.uniform(-0.5, 0.5, (2, RATE * 2)).astype(np.float32)}
    p = Project()
    p.add_source("/song.wav").frames = RATE * 2
    p.tracks = [Track("t", clips)]
    return p, sources


def test_every_clip_edge_gets_a_micro_fade() -> None:
    p, sources = noise_project([Clip("s1", 1000, 10_000, source_offset=500)])
    out = render(build_snapshot(p, sources), 12_000, 1024)
    raw = sources["s1"][:, 500:10_500] * pan_gains(0.0)[0]  # center pan: -3 dB
    assert abs(out[0, 1000]) < abs(raw[0, 0]) * 0.05
    middle = slice(MICRO_FADE, -MICRO_FADE)
    assert np.allclose(out[:, 1000:11_000][:, middle], raw[:, middle])


def test_a_cut_that_was_not_moved_sounds_identical() -> None:
    clip = Clip("s1", 0, RATE * 2)
    p, sources = noise_project([clip])
    before = render(build_snapshot(p, sources), RATE * 2, 1024)
    split_clips(p, [clip], 30_000).redo(p)
    np.testing.assert_array_equal(render(build_snapshot(p, sources), RATE * 2, 1024), before)


def test_acceptance_ten_cuts_rearrange_undo_all_redo_all() -> None:
    """Cut a song in 10 with Ctrl+E, rearrange, undo everything, redo everything."""
    clip = Clip("s1", 0, RATE * 2)
    p, sources = noise_project([clip])
    total = RATE * 4

    def sound() -> np.ndarray:
        return render(build_snapshot(p, sources), total, 1024)

    original = sound()
    done = []
    for k in range(1, 10):
        cmd = split_clips(p, list(p.tracks[0].clips), k * RATE * 2 // 10)
        cmd.redo(p)
        done.append(cmd)
    assert len(p.tracks[0].clips) == 10
    rng = random.Random(3)
    for _ in range(10):
        piece = rng.choice(p.tracks[0].clips)
        cmd = move_clips(p, [piece], rng.randint(-RATE // 2, RATE), 0)
        if cmd:
            cmd.redo(p)
            done.append(cmd)
    rearranged = sound()
    assert not np.array_equal(rearranged, original)

    for cmd in reversed(done):
        cmd.undo(p)
    assert len(p.tracks[0].clips) == 1
    np.testing.assert_array_equal(sound(), original)
    for cmd in done:
        cmd.redo(p)
    np.testing.assert_array_equal(sound(), rearranged)
