import numpy as np

from dawvas.audio.mixer import Mixer, MixSnapshot, PlayClip, PlayTrack


def ramp(n: int, channels: int = 2) -> np.ndarray:
    return np.tile(np.arange(n, dtype=np.float32), (channels, 1)) + 1


def render_all(snapshot: MixSnapshot, total: int, block: int) -> np.ndarray:
    mixer = Mixer(block)
    out = np.zeros((2, total), np.float32)
    for pos in range(0, total, block):
        n = min(block, total - pos)
        out[:, pos : pos + n] = mixer.render(snapshot, pos, n)
    return out


def test_clip_lands_at_its_start_with_offset() -> None:
    src = ramp(100)
    snap = MixSnapshot((PlayTrack.of([PlayClip(src, start=10, offset=5, length=20)]),))
    out = render_all(snap, 50, 16)
    assert np.all(out[:, :10] == 0)
    np.testing.assert_array_equal(out[:, 10:30], src[:, 5:25])
    assert np.all(out[:, 30:] == 0)


def test_tracks_sum_and_mono_is_duplicated() -> None:
    mono = np.ones((1, 40), np.float32)
    stereo = np.full((2, 40), 0.5, np.float32)
    snap = MixSnapshot(
        (
            PlayTrack.of([PlayClip(mono, 0, 0, 40)]),
            PlayTrack.of([PlayClip(stereo, 0, 0, 40)]),
        )
    )
    out = render_all(snap, 40, 40)
    assert np.allclose(out, 1.5)


def test_block_size_does_not_change_the_result() -> None:
    rng = np.random.default_rng(0)
    src = rng.standard_normal((2, 5000)).astype(np.float32)
    clips = [
        PlayClip(src, start=s, offset=o, length=n)
        for s, o, n in [(0, 0, 700), (650, 100, 900), (3000, 2000, 1500), (10, 4000, 30)]
    ]
    snap = MixSnapshot((PlayTrack.of(clips),))
    reference = render_all(snap, 5000, 5000)
    for block in (64, 100, 512, 1024):
        np.testing.assert_allclose(render_all(snap, 5000, block), reference, atol=1e-6)


def test_index_only_visits_nearby_clips() -> None:
    src = np.ones((1, 100), np.float32)
    track = PlayTrack.of([PlayClip(src, start=i * 100, offset=0, length=100) for i in range(50)])
    window = track.clips_between(2050, 2150)
    assert list(window) == [20, 21]


def test_index_handles_a_long_clip_under_short_ones() -> None:
    src = np.ones((1, 10_000), np.float32)
    long = PlayClip(src, start=0, offset=0, length=10_000)
    short = [PlayClip(src, start=s, offset=0, length=10) for s in (100, 200, 300)]
    track = PlayTrack.of([long, *short])
    assert 0 in track.clips_between(5000, 5100)


def test_snapshot_length() -> None:
    src = np.ones((1, 10), np.float32)
    snap = MixSnapshot((PlayTrack.of([PlayClip(src, 90, 0, 10)]), PlayTrack.of([])))
    assert snap.length == 100
    assert MixSnapshot().length == 0
