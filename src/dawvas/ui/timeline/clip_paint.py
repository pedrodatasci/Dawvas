"""Drawing of lanes and clips. Everything is limited to the dirty rect of the paint event."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF

from dawvas.audio.peaks import Peaks, column_minmax
from dawvas.model.project import Project
from dawvas.ui.timeline.ticks import grid_lines, grid_step, time_ticks
from dawvas.ui.timeline.view import TimelineView
from dawvas.ui.timeline.waveform import waveform_image
from dawvas.ui.tosco import Paint

LABEL_H = 17
HANDLE = 9  # fade handle square, px
MIN_HANDLES_W = 3 * HANDLE  # narrower clips show no fade handles
CURVE_POINTS = 24
LANE_ALT = QColor(236, 236, 236)
GRID = QColor(215, 215, 215)
BAR = QColor(150, 150, 150)
DROP = QColor(255, 255, 160)
# Clip colors (light ones from Paint's palette: the blue waveform must show; yellow means
# selected). Key (saved in the project) -> menu name, color.
CLIP_COLORS: dict[str, tuple[str, QColor]] = {
    "": ("Cinza (padrão)", Paint.SILVER),
    "green": ("Verde", QColor(181, 230, 29)),
    "pink": ("Rosa", QColor(255, 174, 201)),
    "sky": ("Azul-claro", QColor(153, 217, 234)),
    "lavender": ("Lilás", Paint.LAVENDER),
    "sand": ("Areia", QColor(239, 228, 176)),
    "orange": ("Laranja", Paint.ORANGE),
}


@dataclass(slots=True)
class ClipLook:
    label: str
    body: QColor
    text: QColor
    data: np.ndarray | None = None  # waveform source, when decoded
    peaks: Peaks | None = None
    source_start: float = 0.0  # source frame under the clip's left edge
    fpp: float = 1.0
    gain: float = 1.0
    fade_in: float = 0.0  # px
    fade_out: float = 0.0  # px


def fade_handles(rect: QRect, fade_in: float, fade_out: float) -> tuple[QRect, QRect] | None:
    """Fade-in and fade-out handle squares (top corners, moving with the fades)."""
    if rect.width() < MIN_HANDLES_W:
        return None
    lo, hi = rect.left() + HANDLE // 2 + 1, rect.right() - HANDLE // 2 - 1
    x_in = min(max(rect.left() + fade_in, lo), hi)
    x_out = min(max(rect.right() - fade_out, lo), hi)
    y = rect.top() + 2
    return (
        QRect(round(x_in) - HANDLE // 2, y, HANDLE, HANDLE),
        QRect(round(x_out) - HANDLE // 2, y, HANDLE, HANDLE),
    )


def grid_marks(view: TimelineView, project: Project, width: int) -> list[tuple[float, QColor]]:
    """Musical grid while snapping (bar lines darker), plain time lines otherwise."""
    if not view.snap:
        return [(x, GRID) for x, _ in time_ticks(view, width)]
    step = grid_step(view, project.bpm, project.beats_per_bar)
    bar = 60.0 / project.bpm * project.beats_per_bar * project.rate
    return [(x, BAR if is_bar else GRID) for x, is_bar in grid_lines(view, width, step, bar)]


def draw_lane(p: QPainter, rect: QRect, row: int) -> None:
    p.fillRect(rect, LANE_ALT if row % 2 else Paint.WHITE)
    p.fillRect(rect.left(), rect.bottom(), rect.width(), 1, Paint.GRAY)


def draw_clip(p: QPainter, rect: QRect, dirty: QRect, bounds: QRect, look: ClipLook) -> None:
    """``rect`` is the whole clip (may reach far off-screen); ``bounds`` is the widget."""
    visible = rect.intersected(dirty)
    if visible.isEmpty():
        return
    p.fillRect(visible, look.body)

    if look.data is not None and look.peaks is not None:
        wave = rect.adjusted(2, LABEL_H, -2, -3)
        x0, x1 = max(wave.left(), dirty.left()), min(wave.right(), dirty.right())
        if x1 >= x0 and wave.height() > 2:
            start = look.source_start + (x0 - rect.left()) * look.fpp
            lo, hi = column_minmax(look.data, look.peaks, start, look.fpp, x1 - x0 + 1)
            if look.gain != 1.0:
                lo, hi = lo * look.gain, hi * look.gain
            p.drawImage(x0, wave.top(), waveform_image(lo, hi, wave.height(), Paint.BLUE))

    p.save()
    p.setClipRect(visible)
    _draw_fades(p, rect.adjusted(1, LABEL_H, -1, -2), look)
    pen = QPen(Paint.BLACK, 2)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(rect.intersected(bounds.adjusted(-4, -4, 4, 4)).adjusted(1, 1, -1, -1))
    handles = fade_handles(rect, look.fade_in, look.fade_out)
    if handles is not None and look.data is not None:
        p.setPen(QPen(Paint.BLACK, 1))
        p.setBrush(Paint.WHITE)
        for handle in handles:
            p.drawRect(handle)
    p.setPen(look.text)
    label_x = max(rect.left(), bounds.left()) + 6 + HANDLE  # sticks to the left on scroll
    p.drawText(
        QRect(label_x, rect.top() + 2, max(0, rect.right() - label_x - 4), LABEL_H),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        look.label,
    )
    p.restore()


def _curve(x0: float, width: float, top: float, bottom: float, rising: bool) -> list[QPointF]:
    """Equal-power fade shape, as heard: gain sin(t * pi/2) drawn from bottom (0) to top (1)."""
    points = []
    for i in range(CURVE_POINTS + 1):
        t = i / CURVE_POINTS
        g = math.sin((t if rising else 1 - t) * math.pi / 2)
        points.append(QPointF(x0 + t * width, bottom - g * (bottom - top)))
    return points


def _draw_fades(p: QPainter, area: QRect, look: ClipLook) -> None:
    """Hatches the part each fade takes away and draws its curve."""
    top, bottom = float(area.top()), float(area.bottom())
    fades = []
    if look.fade_in >= 1:
        curve = _curve(area.left(), look.fade_in, top, bottom, rising=True)
        fades.append((curve, QPointF(area.left(), top)))
    if look.fade_out >= 1:
        curve = _curve(area.right() - look.fade_out, look.fade_out, top, bottom, rising=False)
        fades.append((curve, QPointF(area.right(), top)))
    for curve, corner in fades:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(Paint.GRAY, Qt.BrushStyle.BDiagPattern))
        p.drawPolygon(QPolygonF([*curve, corner]))
        p.setPen(QPen(Paint.BLACK, 2))
        p.drawPolyline(QPolygonF(curve))
