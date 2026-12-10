import itertools

from dawvas.ui.timeline.ticks import bar_ticks, time_label, time_step, time_ticks
from dawvas.ui.timeline.view import MAX_FPP, MIN_FPP, TRACK_H, TimelineView


def test_zoom_keeps_the_frame_under_the_mouse() -> None:
    view = TimelineView(48000, fpp=480.0, left=48000.0)
    anchor = view.frame_at(300)
    view.zoom(2.0, 300)
    assert view.fpp == 240.0
    assert abs(view.frame_at(300) - anchor) < 1e-6


def test_zoom_limits() -> None:
    view = TimelineView(48000)
    for _ in range(100):
        view.zoom(2.0, 0)
    assert view.fpp == MIN_FPP
    for _ in range(100):
        view.zoom(0.5, 0)
    assert view.fpp == MAX_FPP and view.left == 0


def test_rows() -> None:
    view = TimelineView(48000, top=TRACK_H // 2)
    assert view.row_at(0) == 0 and view.row_at(TRACK_H) == 1
    assert view.row_y(1) == TRACK_H // 2


def test_time_ticks_are_readable_at_any_zoom() -> None:
    for fpp in (MIN_FPP, 48.0, 480.0, 4800.0, MAX_FPP):
        view = TimelineView(48000, fpp=fpp)
        ticks = time_ticks(view, 1500)
        xs = [x for x, _ in ticks]
        assert ticks and all(b - a >= 79 for a, b in itertools.pairwise(xs))
    assert time_step(TimelineView(48000, fpp=480.0)) == 1


def test_time_labels() -> None:
    assert time_label(75, 5) == "1:15"
    assert time_label(1.5, 0.5) == "0:01.5"


def test_bar_ticks() -> None:
    view = TimelineView(48000, fpp=480.0)  # 100 px/s; 120 bpm 4/4 -> a bar every 2 s
    ticks = bar_ticks(view, 1000, 120.0, 4)
    assert ticks[:3] == [(0.0, 1), (200.0, 2), (400.0, 3)]
