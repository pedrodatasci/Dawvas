import numpy as np
import pytest

from dawvas.drums import parse_variant, variant_name
from dawvas.drums.grid import Grid, analyse, is_playing, variant
from dawvas.drums.kit import CEILING, KIT_ORDER, render, sounds
from dawvas.model.commands import add_drums, swap_sources
from dawvas.model.project import Clip, Project, Track
from drum_take import RATE, drum_take


@pytest.fixture(scope="module")
def take() -> dict:
    d = drum_take()
    d["grid"] = analyse(d["audio"], RATE, lambda v: None)
    return d


def played(take: dict) -> np.ndarray:
    lo, hi = take["rest"]
    beats = take["beats"]
    return beats[(beats < lo) | (beats >= hi)]


def test_the_tempo_is_found_though_it_drifts(take) -> None:
    assert abs(take["grid"].bpm - take["bpm"]) / take["bpm"] < 0.04


def test_every_beat_lands_where_the_strum_starts(take) -> None:
    found = np.array(take["grid"].beats)
    error = np.array([np.min(np.abs(found - t)) for t in played(take)])
    assert np.percentile(error, 95) < 0.012 and error.max() < 0.02


def test_the_one_is_where_the_chord_changes_not_the_first_beat(take) -> None:
    grid = take["grid"]
    found = np.array(grid.beats)
    ones = take["beats"][take["downbeat"] :: 4]
    for t in ones:
        k = int(np.argmin(np.abs(found - t)))
        assert (k - grid.downbeat) % 4 == 0


def test_the_rest_is_not_playing_and_the_rest_of_the_take_is(take) -> None:
    grid = take["grid"]
    lo, hi = take["rest"]
    assert not is_playing(grid, np.linspace(lo + 0.5, hi - 0.3, 20)).any()
    assert is_playing(grid, played(take)).all()


def test_half_and_double_tempo_keep_the_ones_and_shift_moves_them() -> None:
    beats = list(np.arange(16) * 0.5 + 0.25)  # "1" on the 2nd beat (index 1)
    grid = Grid(beats, 1, [(0.0, 9.0)], 0.5, 120.0)
    ones = {round(b, 3) for b in beats[1::4]}

    def ones_of(tempo: int, shift: int = 0) -> set[float]:
        b, d = variant(grid, tempo, shift)
        return {round(x, 3) for x in b[d::4]}

    found, d = variant(grid, 0, 0)
    assert list(found) == beats and d == 1
    half, _ = variant(grid, -1, 0)
    assert len(half) == 8 and np.allclose(np.diff(half), 1.0)
    assert ones_of(-1) <= ones  # a bar of half tempo is two bars: every other "1"
    double, _ = variant(grid, 1, 0)
    assert len(double) == 31 and np.allclose(np.diff(double), 0.25)
    assert ones_of(1) == {round(b, 3) for b in beats[1::2]}  # a bar is now two beats long
    assert ones_of(0, 1) == {round(b, 3) for b in beats[2::4]}
    assert ones_of(0, 4) == ones_of(0, 0)


def test_the_pattern_kick_on_one_and_three_snare_on_two_and_four() -> None:
    beats = list(np.arange(12) * 0.5 + 0.5)
    grid = Grid(beats, 0, [(0.0, 7.0)], 0.5, 120.0)
    kick, snare, hat, crash = (x[0] for x in render(grid, 0, 0, 7 * RATE, RATE))

    def starts(x: np.ndarray) -> list[float]:
        env = np.convolve(np.abs(x), np.ones(480), "full")[: len(x)]  # the last 10 ms
        on = env > 1e-3
        edges = np.flatnonzero(on[1:] & ~on[:-1]) + 1
        return [round(e / RATE, 2) for e in edges]

    assert starts(kick) == [round(b, 2) for b in beats[0::2]]
    assert starts(snare) == [round(b, 2) for b in beats[1::2]]
    assert starts(crash) == [0.5]  # the first "1" only
    eighths = np.flatnonzero(np.abs(hat[int(0.74 * RATE) : int(0.76 * RATE)]) > 1e-4)
    assert eighths.size  # the hat between the first two beats


def test_no_drums_while_the_guitar_rests_and_a_crash_when_it_comes_back(take) -> None:
    lo, hi = take["rest"]
    length = take["audio"].shape[1]
    tracks = render(take["grid"], 0, 0, length, RATE)
    tail = int(0.5 * RATE)  # a hit's ring just before the rest
    for x in tracks:
        assert not np.abs(x[0, int(lo * RATE) + tail : int(hi * RATE) - 2400]).max() > 0
    crash = tracks[3][0]
    after = np.flatnonzero(np.abs(crash[int(hi * RATE) - 2400 :]) > 1e-4)
    assert after.size and after[0] / RATE < 0.1  # on the "1" where it starts again


def test_the_drums_are_the_same_every_time_and_sit_under_the_guitar(take) -> None:
    length = take["audio"].shape[1]
    a = render(take["grid"], 0, 0, length, RATE)
    b = render(take["grid"], 0, 0, length, RATE)
    assert all(np.array_equal(x, y) for x, y in zip(a, b, strict=True))
    peak = np.abs(take["audio"]).max()
    for x in a:
        assert x.dtype == np.float32 and x.shape == (1, length)
        assert np.abs(x).max() <= min(CEILING, peak)
    assert set(sounds(RATE)) == set(KIT_ORDER)


def test_the_grid_is_saved_and_read_back(tmp_path, take) -> None:
    path = tmp_path / "grade.json"
    take["grid"].save(path)
    assert Grid.load(path) == take["grid"]


def test_variant_folder_names_go_both_ways() -> None:
    for tempo in (-1, 0, 1):
        for shift in range(4):
            assert parse_variant(variant_name(tempo, shift)) == (tempo, shift)
    for junk in ("", "t", "t+2s0", "t0s4", "x+0s0", "t+0s", "t+0s1x", "t0s1"):
        assert parse_variant(junk) is None


def test_drum_tracks_go_under_the_guitar_which_keeps_playing() -> None:
    p = Project()
    guitar_src = p.add_source("/violao.wav")
    clip = Clip(guitar_src.id, start=48_000, length=96_000, source_offset=10_000, gain=0.5)
    guitar, other = Track("violão", [clip]), Track("outra")
    p.tracks = [guitar, other]
    pieces = [("Bumbo", p.add_source("/d/bumbo.flac")), ("Caixa", p.add_source("/d/caixa.flac"))]
    command = add_drums(p, clip, pieces)
    command.redo(p)
    assert [t.name for t in p.tracks] == ["violão", "Bumbo", "Caixa", "outra"]
    assert not guitar.mute
    for track, (_, source) in zip(p.tracks[1:3], pieces, strict=True):
        (c,) = track.clips
        assert (c.source_id, c.start, c.length, c.source_offset, c.gain) == (
            source.id, 48_000, 96_000, 0, 1.0,
        )  # fmt: skip
    command.undo(p)
    assert p.tracks == [guitar, other]
    assert add_drums(p, Clip("s9", 0, 10), pieces) is None


def test_making_the_drums_again_swaps_the_sources_of_every_clip_and_undo_swaps_back() -> None:
    p = Project()
    a, b = p.add_source("/d/t+0s0/bumbo.flac"), p.add_source("/d/t+1s0/bumbo.flac")
    first, second = Clip(a.id, 0, 100), Clip(a.id, 100, 50, source_offset=100)  # it was cut
    other = Clip("s9", 0, 10)
    p.tracks = [Track("Bumbo", [first, second]), Track("x", [other])]
    command = swap_sources(p, {a.id: b.id}, "Bateria: dobro do tempo")
    command.redo(p)
    assert (first.source_id, second.source_id, other.source_id) == (b.id, b.id, "s9")
    assert second.source_offset == 100
    command.undo(p)
    assert (first.source_id, second.source_id) == (a.id, a.id)
    assert swap_sources(p, {"nope": b.id}, "x") is None
