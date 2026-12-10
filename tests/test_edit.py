import pytest

from dawvas.model.edit import (
    clips_at,
    duplicate_clips,
    edit_clips,
    gain_db,
    remove_clips,
    set_fade_in,
    set_fade_out,
    split_clips,
    state_of,
    trim_end,
    trim_start,
    with_gain_db,
)
from dawvas.model.project import Clip, Project, Track


def project_with(*clips: Clip, source_frames: int = 10_000) -> Project:
    p = Project()
    p.add_source("/a.wav").frames = source_frames
    p.tracks = [Track("t", list(clips))]
    return p


def snapshot(p: Project) -> list:
    return [[(id(c), *state_of(c)) for c in t.clips] for t in p.tracks]


def test_split_in_the_middle_makes_two_contiguous_pieces() -> None:
    clip = Clip("s1", start=1000, length=4000, source_offset=500, fade_in=100, fade_out=200)
    p = project_with(clip)
    cmd = split_clips(p, [clip], 3000)
    cmd.redo(p)
    left, right = p.tracks[0].clips
    assert left is clip and cmd.pieces == [left, right]
    assert (left.start, left.length, left.source_offset) == (1000, 2000, 500)
    assert (right.start, right.length, right.source_offset) == (3000, 2000, 2500)
    assert (left.fade_in, left.fade_out, right.fade_in, right.fade_out) == (100, 0, 0, 200)


@pytest.mark.parametrize("frame", [1000, 5000, 0, 9000])
def test_split_on_an_edge_or_outside_does_nothing(frame: int) -> None:
    clip = Clip("s1", start=1000, length=4000)
    assert split_clips(project_with(clip), [clip], frame) is None


def test_split_then_undo_restores_the_identical_state() -> None:
    a, b = Clip("s1", 0, 3000, gain=0.5, fade_in=10, fade_out=2500), Clip("s1", 3000, 3000)
    p = project_with(a, b)
    before = snapshot(p)
    cmd = split_clips(p, [a, b], 2000)
    cmd.redo(p)
    assert len(p.tracks[0].clips) == 3  # only ``a`` is under 2000
    assert a.fade_in + a.fade_out <= a.length
    cmd.undo(p)
    assert snapshot(p) == before
    cmd.redo(p)
    cmd.undo(p)
    assert snapshot(p) == before


def test_split_only_the_given_clips_and_clips_at() -> None:
    a, b = Clip("s1", 0, 3000), Clip("s1", 1000, 3000)
    p = project_with(a, b)
    assert clips_at(p, 2000) == [a, b]
    assert clips_at(p, 3000) == [b]
    split_clips(p, [b], 2000).redo(p)
    assert [c.length for c in p.tracks[0].clips] == [3000, 1000, 2000]


def test_trim_never_passes_the_source() -> None:
    clip = Clip("s1", start=1000, length=4000, source_offset=500)
    project_with(clip, source_frames=6000)
    assert trim_start(clip, 0).start == 500  # can reveal only the 500 frames before
    assert trim_start(clip, 0).source_offset == 0
    assert trim_end(clip, 99_999, 6000).length == 5500  # source has 5500 frames left
    assert trim_start(clip, 99_999).length == 1  # never empty
    assert trim_end(clip, -5, 6000).length == 1


def test_trim_start_keeps_the_audio_in_place() -> None:
    clip = Clip("s1", start=1000, length=4000, source_offset=500)
    new = trim_start(clip, 1600)
    assert (new.start, new.length, new.source_offset) == (1600, 3400, 1100)
    assert new.start - new.source_offset == clip.start - clip.source_offset


def test_trim_and_fades_stay_inside_the_clip() -> None:
    clip = Clip("s1", 0, 1000, fade_in=600, fade_out=300)
    assert set_fade_in(clip, 5000).fade_in == 700
    assert set_fade_out(clip, -10).fade_out == 0
    short = trim_end(clip, 500, 10_000)
    assert short.fade_in + short.fade_out <= short.length


def test_gain_in_db_round_trip_and_clamp() -> None:
    clip = Clip("s1", 0, 1000)
    assert gain_db(clip) == 0.0
    assert with_gain_db(clip, -6.0).gain == pytest.approx(0.501, abs=1e-3)
    assert with_gain_db(clip, 99).gain == pytest.approx(10 ** (24 / 20))


def test_edit_clips_skips_no_change_and_undoes() -> None:
    clip = Clip("s1", 0, 1000)
    p = project_with(clip)
    assert edit_clips([(clip, state_of(clip))], "x") is None
    cmd = edit_clips([(clip, set_fade_in(clip, 100))], "Fade in")
    cmd.redo(p)
    assert clip.fade_in == 100
    cmd.undo(p)
    assert clip.fade_in == 0


def test_duplicate_goes_right_after_the_selection() -> None:
    a, b = Clip("s1", 1000, 500), Clip("s1", 2000, 1000)
    p = project_with(a, b)
    cmd = duplicate_clips(p, [a, b])
    cmd.redo(p)
    copies = [c for _, c in cmd.placements]
    assert [c.start for c in copies] == [3000, 4000]  # span 1000..3000 -> shifted 2000
    assert all(c not in (a, b) for c in copies)
    cmd.undo(p)
    assert p.tracks[0].clips == [a, b]
    assert duplicate_clips(p, []) is None


def test_remove_and_undo_keeps_order() -> None:
    a, b, c = Clip("s1", 0, 10), Clip("s1", 20, 10), Clip("s1", 40, 10)
    p = project_with(a, b, c)
    cmd = remove_clips(p, [b])
    cmd.redo(p)
    assert p.tracks[0].clips == [a, c]
    cmd.undo(p)
    assert p.tracks[0].clips == [a, b, c]
