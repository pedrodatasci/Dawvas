from dawvas.model.project import Clip, Project, Track
from dawvas.ui.timeline.snap import Snapper
from dawvas.ui.timeline.ticks import grid_lines, grid_step
from dawvas.ui.timeline.view import TimelineView

BEAT = 24000  # 120 BPM at 48 kHz


def test_grid_step_follows_zoom() -> None:
    assert grid_step(TimelineView(48000, fpp=100.0), 120, 4) == BEAT / 4  # 60 px
    assert grid_step(TimelineView(48000, fpp=1500.0), 120, 4) == BEAT  # 16 px -> beats
    assert grid_step(TimelineView(48000, fpp=48000.0), 120, 4) == 8 * 4 * BEAT  # 8 bars (16 px)


def test_grid_lines_mark_bars() -> None:
    view = TimelineView(48000, fpp=1000.0)
    lines = grid_lines(view, 200, BEAT, 4 * BEAT)
    assert [round(x) for x, _ in lines[:3]] == [0, 24, 48]
    assert [bar for _, bar in lines[:5]] == [True, False, False, False, True]


def test_snapper_prefers_close_edges_then_grid() -> None:
    snap = Snapper([0, 10_000, 50_000], grid=BEAT, tolerance=800)
    assert snap.snap(10_500) == 10_000  # edge within tolerance
    assert snap.snap(13_000) == BEAT  # else nearest grid line (24000 vs 0)
    assert snap.snap(11_000) == 0
    assert Snapper.off().snap(1234.4) == 1234


def test_snap_block_sticks_either_end() -> None:
    snap = Snapper([50_000], grid=BEAT, tolerance=800)
    assert snap.snap_block(40_300, 10_000) == 40_000  # its end touches 50 000
    assert snap.snap_block(49_700, 1000) == 50_000  # its start touches 50 000
    assert snap.snap_block(30_000, 1000) == BEAT


def test_snapper_for_view_ignores_moving_clips_and_needs_snap_on() -> None:
    a, b = Clip("s1", 1000, 500), Clip("s1", 9000, 100)
    p = Project()
    p.tracks = [Track("t", [a, b])]
    view = TimelineView(48000, fpp=100.0)
    assert Snapper.for_view(p, view, 0).edges == []
    view.snap = True
    assert Snapper.for_view(p, view, 7000, moving=[a]).edges == [0, 7000, 9000, 9100]
