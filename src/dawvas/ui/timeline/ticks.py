"""Ruler tick positions: time (m:ss) always, bars when the project has a BPM."""

from __future__ import annotations

from dawvas.ui.timeline.view import TimelineView

TIME_STEPS = (0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800)
MIN_LABEL_PX = 80
MIN_BAR_PX = 40


def time_step(view: TimelineView) -> float:
    """Smallest step (seconds) whose labels are at least MIN_LABEL_PX apart."""
    for step in TIME_STEPS:
        if step * view.rate / view.fpp >= MIN_LABEL_PX:
            return step
    return TIME_STEPS[-1]


def time_label(seconds: float, step: float) -> str:
    minutes, sec = divmod(seconds, 60)
    if step < 0.1:
        return f"{int(minutes)}:{sec:05.2f}"
    if step < 1:
        return f"{int(minutes)}:{sec:04.1f}"
    return f"{int(minutes)}:{round(sec):02d}"


def time_ticks(view: TimelineView, width: float) -> list[tuple[float, str]]:
    """(x, label) for every labelled time tick across ``width`` px."""
    step = time_step(view)
    first = int(view.frame_at(0) / view.rate // step)
    ticks = []
    k = first
    while True:
        seconds = k * step
        x = view.x_of(seconds * view.rate)
        if x > width:
            return ticks
        if x >= -MIN_LABEL_PX:
            ticks.append((x, time_label(seconds, step)))
        k += 1


def bar_ticks(
    view: TimelineView, width: float, bpm: float, beats_per_bar: int
) -> list[tuple[float, int]]:
    """(x, bar number from 1) for the bars that fit, skipping some when zoomed out."""
    bar_frames = 60.0 / bpm * beats_per_bar * view.rate
    every = 1
    while bar_frames * every / view.fpp < MIN_BAR_PX:
        every *= 2
    k = int(view.frame_at(0) // (bar_frames * every)) * every
    ticks = []
    while (x := view.x_of(k * bar_frames)) <= width:
        ticks.append((x, k + 1))
        k += every
    return ticks


MIN_GRID_PX = 14
GRID_BEAT_FRACTIONS = (0.25, 0.5, 1.0)  # sixteenths, eighths, beats; then bars, 2 bars...


def beat_frames(view: TimelineView, bpm: float) -> float:
    return 60.0 / bpm * view.rate


def grid_step(view: TimelineView, bpm: float, beats_per_bar: int) -> float:
    """Frames between grid lines: the finest musical division at least MIN_GRID_PX apart."""
    beat = beat_frames(view, bpm)
    for fraction in GRID_BEAT_FRACTIONS:
        if beat * fraction / view.fpp >= MIN_GRID_PX:
            return beat * fraction
    step = beat * beats_per_bar
    while step / view.fpp < MIN_GRID_PX:
        step *= 2
    return step


def grid_lines(
    view: TimelineView, width: float, step: float, bar: float
) -> list[tuple[float, bool]]:
    """(x, is a bar line) for the grid lines across ``width`` px."""
    k = int(view.frame_at(0) // step)
    lines = []
    while (x := view.x_of(k * step)) <= width:
        frame = k * step
        lines.append((x, abs(frame / bar - round(frame / bar)) < 1e-6))
        k += 1
    return lines
