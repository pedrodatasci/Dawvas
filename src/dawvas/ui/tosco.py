"""Hand-drawn "MS Paint" drawing primitives.

Every shape is deterministic: the same seed always gives the same wobble, so a cached
pixmap can be rebuilt identically and nothing shimmers between repaints.

Typical use, fill first and outline on top::

    scribble_fill(p, rect, Paint.YELLOW, seed=1)
    p.setPen(ink(3))
    wobbly_rect(p, rect, seed=2)
"""

from __future__ import annotations

import functools
import logging
import math
import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPen, QPolygonF

log = logging.getLogger(__name__)

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FALLBACK_FAMILY = "Comic Sans MS"

WOBBLE = 1.2  # default sideways tremble of a stroke, in px
KNOT_SPACING = 18.0  # distance between wobble control points, in px


class Paint:
    """Flat colors from the classic Paint palette."""

    RED = QColor(255, 0, 0)
    YELLOW = QColor(255, 255, 0)
    BLUE = QColor(0, 0, 255)
    BLACK = QColor(0, 0, 0)
    GRAY = QColor(128, 128, 128)
    SILVER = QColor(192, 192, 192)
    WHITE = QColor(255, 255, 255)
    ORANGE = QColor(255, 127, 39)  # pedal bodies: from the newer Paint palette
    GREEN = QColor(34, 177, 76)
    INDIGO = QColor(63, 72, 204)
    DARK_RED = QColor(136, 0, 21)  # an LED that is off
    BROWN = QColor(185, 122, 87)  # wood
    TURQUOISE = QColor(0, 162, 232)
    PURPLE = QColor(163, 73, 164)
    LAVENDER = QColor(200, 191, 231)

    ALL = (
        RED,
        YELLOW,
        BLUE,
        BLACK,
        GRAY,
        SILVER,
        WHITE,
        ORANGE,
        GREEN,
        INDIGO,
        DARK_RED,
        BROWN,
        TURQUOISE,
        PURPLE,
        LAVENDER,
    )


def ink(width: float = 2.0, color: QColor = Paint.BLACK) -> QPen:
    """A round-tipped pen, like Paint's brush tool."""
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


# --- paths -------------------------------------------------------------------------------


def _smooth_path(points: list[QPointF]) -> QPainterPath:
    """Quadratic curves through the midpoints: keeps the wobble but no sharp kinks."""
    path = QPainterPath(points[0])
    for i in range(1, len(points) - 1):
        path.quadTo(points[i], (points[i] + points[i + 1]) / 2)
    path.lineTo(points[-1])
    return path


def line_path(a: QPointF, b: QPointF, seed: int, amp: float = WOBBLE) -> QPainterPath:
    """Path of a slightly trembling stroke from ``a`` to ``b``."""
    rng = random.Random(seed)
    dx, dy = b.x() - a.x(), b.y() - a.y()
    length = math.hypot(dx, dy)
    if length < 1e-6:
        path = QPainterPath(a)
        path.lineTo(b)
        return path
    nx, ny = -dy / length, dx / length
    count = max(2, round(length / KNOT_SPACING) + 1)
    points = []
    for i in range(count):
        t = i / (count - 1)
        off = rng.uniform(-amp, amp)
        points.append(QPointF(a.x() + dx * t + nx * off, a.y() + dy * t + ny * off))
    return _smooth_path(points)


def rect_path(rect: QRectF, seed: int, amp: float = WOBBLE, overshoot: float = 3.0) -> QPainterPath:
    """Four separate strokes whose ends run a little past the corners, as drawn by hand."""
    rng = random.Random(seed)
    corners = [rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft()]
    path = QPainterPath()
    for i in range(4):
        a, b = corners[i], corners[(i + 1) % 4]
        d = b - a
        length = math.hypot(d.x(), d.y()) or 1.0
        unit = d / length
        a2 = a - unit * rng.uniform(0.0, overshoot)
        b2 = b + unit * rng.uniform(0.0, overshoot)
        path.addPath(line_path(a2, b2, rng.randrange(1 << 30), amp))
    return path


def circle_path(center: QPointF, radius: float, seed: int, amp: float = WOBBLE) -> QPainterPath:
    """A not-quite-round circle whose stroke ends a bit past where it started."""
    rng = random.Random(seed)
    amp = min(amp, radius * 0.12)
    rx = radius * (1 + rng.uniform(-0.03, 0.03))
    ry = radius * (1 + rng.uniform(-0.03, 0.03))
    start = rng.uniform(0.0, math.tau)
    sweep = math.tau + rng.uniform(0.05, 0.3)
    count = max(10, round(math.tau * radius / KNOT_SPACING * 1.5))
    points = []
    for i in range(count + 1):
        angle = start + sweep * i / count
        off = rng.uniform(-amp, amp)
        points.append(
            QPointF(
                center.x() + (rx + off) * math.cos(angle),
                center.y() + (ry + off) * math.sin(angle),
            )
        )
    return _smooth_path(points)


# --- drawing -----------------------------------------------------------------------------


def wobbly_line(p: QPainter, a: QPointF, b: QPointF, seed: int, amp: float = WOBBLE) -> None:
    """Strokes a trembling line with the painter's current pen."""
    p.strokePath(line_path(a, b, seed, amp), p.pen())


def wobbly_rect(p: QPainter, rect: QRectF, seed: int, amp: float = WOBBLE) -> None:
    """Strokes a hand-drawn rectangle with the painter's current pen."""
    p.strokePath(rect_path(rect, seed, amp), p.pen())


def wobbly_circle(
    p: QPainter, center: QPointF, radius: float, seed: int, amp: float = WOBBLE
) -> None:
    """Strokes a hand-drawn circle with the painter's current pen."""
    p.strokePath(circle_path(center, radius, seed, amp), p.pen())


def _resample(polygon: QPolygonF, step: float) -> list[QPointF]:
    """Points every ``step`` px along the closed outline of ``polygon``."""
    pts = [polygon[i] for i in range(polygon.size())]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        d = b - a
        n = max(1, math.ceil(math.hypot(d.x(), d.y()) / step))
        out.extend(a + d * (k / n) for k in range(n))
    return out


def scribble_fill(
    p: QPainter, shape: QRectF | QPainterPath, color: QColor, seed: int, bleed: float = 2.5
) -> None:
    """Flat fill that spills a little past the outline, like a careless bucket fill.

    ``shape`` is the clean shape (a rect, or e.g. a path with ``addEllipse``); draw the
    wobbly outline on top of it afterwards.
    """
    if isinstance(shape, QRectF):
        path = QPainterPath()
        path.addRect(shape)
    else:
        path = shape
    polygon = path.toFillPolygon()
    if polygon.size() < 3:
        return
    rng = random.Random(seed)
    center = polygon.boundingRect().center()
    shift = QPointF(rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5)) * bleed
    spilled = []
    for pt in _resample(polygon, 8.0):
        out = pt - center
        norm = math.hypot(out.x(), out.y()) or 1.0
        spilled.append(pt + out * (rng.uniform(0.0, bleed) / norm) + shift)

    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawPolygon(QPolygonF(spilled))
    p.restore()


# --- font --------------------------------------------------------------------------------


@functools.cache
def _hand_family() -> str:
    """Registers the bundled handwritten font once; needs a QGuiApplication."""
    family = None
    for ttf in sorted(FONT_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(ttf))
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        if families and family is None:
            family = families[0]
    if family is None:
        log.warning("bundled font not found in %s, using %s", FONT_DIR, FALLBACK_FAMILY)
        return FALLBACK_FAMILY
    return family


def hand_font(point_size: float, bold: bool = False) -> QFont:
    """The handwritten UI font (Comic Neue, OFL)."""
    font = QFont(_hand_family())
    font.setPointSizeF(point_size)
    font.setBold(bold)
    return font
