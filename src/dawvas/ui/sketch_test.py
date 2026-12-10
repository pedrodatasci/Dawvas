"""Test screen for the drawing primitives: a fake pedal plus the palette."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QPixmap
from PySide6.QtWidgets import QWidget

from dawvas.ui.tosco import (
    Paint,
    hand_font,
    ink,
    scribble_fill,
    wobbly_circle,
    wobbly_line,
    wobbly_rect,
)

SIZE = QSize(520, 460)


def _disc(center: QPointF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(center, radius, radius)
    return path


def draw_knob(p: QPainter, center: QPointF, value: float, label: str, seed: int) -> None:
    """Black knob with a white pointer; ``value`` in 0..1 maps to -135°..+135°."""
    radius = 20.0
    scribble_fill(p, _disc(center, radius), Paint.BLACK, seed, bleed=1.5)
    p.setPen(ink(2.5))
    wobbly_circle(p, center, radius, seed + 1)
    angle = math.radians(-135 + 270 * value)
    tip = center + QPointF(math.sin(angle), -math.cos(angle)) * (radius - 4)
    p.setPen(ink(3, Paint.WHITE))
    wobbly_line(p, center, tip, seed + 2, amp=0.6)
    p.setPen(ink())
    p.setFont(hand_font(9, bold=True))
    box = QRectF(center.x() - 40, center.y() + radius + 4, 80, 18)
    p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)


def draw_fake_pedal(p: QPainter, body: QRectF) -> None:
    """A yellow overdrive-style pedal built only from the tosco primitives."""
    scribble_fill(p, body, Paint.YELLOW, seed=10, bleed=3)
    p.setPen(ink(3))
    wobbly_rect(p, body, seed=11)

    screws = body.adjusted(12, 12, -12, -12)
    p.setPen(ink(1.5))
    for i, screw in enumerate(
        (screws.topLeft(), screws.topRight(), screws.bottomLeft(), screws.bottomRight())
    ):
        wobbly_circle(p, screw, 4, seed=20 + i)

    cx = body.center().x()
    for i, (label, value) in enumerate((("DRIVE", 0.7), ("TOM", 0.45), ("VOLUME", 0.6))):
        draw_knob(p, QPointF(cx + (i - 1) * 62, body.top() + 58), value, label, seed=30 + 3 * i)

    led = QPointF(cx, body.top() + 140)
    scribble_fill(p, _disc(led, 7), Paint.RED, seed=40, bleed=1.5)
    p.setPen(ink(2))
    wobbly_circle(p, led, 7, seed=41)

    label = QRectF(body.left() + 22, body.top() + 165, body.width() - 44, 54)
    scribble_fill(p, label, Paint.WHITE, seed=50, bleed=1.5)
    p.setPen(ink(2))
    wobbly_rect(p, label, seed=51)
    p.setFont(hand_font(20, bold=True))
    p.drawText(label, Qt.AlignmentFlag.AlignCenter, "TOSCO DRIVE")

    switch = QPointF(cx, body.bottom() - 58)
    scribble_fill(p, _disc(switch, 26), Paint.SILVER, seed=60)
    p.setPen(ink(3))
    wobbly_circle(p, switch, 26, seed=61)
    p.setPen(ink(2, Paint.GRAY))
    wobbly_circle(p, switch, 15, seed=62)


def draw_palette(p: QPainter, top_left: QPointF) -> None:
    for i, color in enumerate(Paint.ALL):
        swatch = QRectF(top_left.x() + i * 34, top_left.y(), 26, 26)
        scribble_fill(p, swatch, color, seed=100 + i, bleed=1.5)
        p.setPen(ink(2))
        wobbly_rect(p, swatch, seed=200 + i, amp=0.8)


class SketchTest(QWidget):
    """Draws everything once into a pixmap; repaints just blit the cache."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Teste do traço")
        self.setFixedSize(SIZE)
        self._cache: QPixmap | None = None

    def render_cache(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pixmap = QPixmap(SIZE * dpr)
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Paint.WHITE)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(ink())
        p.setFont(hand_font(14, bold=True))
        p.drawText(QRectF(20, 12, 480, 30), Qt.AlignmentFlag.AlignLeft, "teste do traço tosco")
        wobbly_line(p, QPointF(20, 44), QPointF(230, 46), seed=1)
        draw_fake_pedal(p, QRectF(150, 70, 220, 330))
        draw_palette(p, QPointF(20, 420))
        p.end()
        return pixmap

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._cache is None or self._cache.devicePixelRatio() != self.devicePixelRatioF():
            self._cache = self.render_cache()
        QPainter(self).drawPixmap(0, 0, self._cache)
