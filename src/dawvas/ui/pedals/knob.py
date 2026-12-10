"""Hand-drawn knob: drag vertically, Shift for fine control, double-click resets, wheel works.

The body is drawn once into a cached pixmap; each repaint only draws the pointer. With a
``skin`` (a PNG drawn in Paint, pointer up), the image is drawn rotated instead.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from dawvas.ui.tosco import Paint, ink, scribble_fill, wobbly_circle, wobbly_line

DRAG_PX = 160  # vertical pixels for the full range
FINE = 8  # Shift divides the speed by this
WHEEL_STEPS = 40  # wheel notches for the full range
SWEEP = 135  # degrees each side of 12 o'clock


class Knob(QWidget):
    valueChanged = Signal(float)
    released = Signal()

    def __init__(
        self,
        minimum: float,
        maximum: float,
        default: float,
        size: int = 30,
        seed: int = 0,
        parent: QWidget | None = None,
        skin: QPixmap | None = None,
    ) -> None:
        super().__init__(parent)
        self.skin = skin
        self.minimum, self.maximum, self.default = minimum, maximum, default
        self._value = default
        self._seed = seed
        self._drag_y: float | None = None
        self._cache: QPixmap | None = None
        self.setFixedSize(QSize(size, size))
        self.setCursor(Qt.CursorShape.SizeVerCursor)

    def value(self) -> float:
        return self._value

    def setValue(self, value: float, emit: bool = False) -> None:
        value = min(max(value, self.minimum), self.maximum)
        if value == self._value:
            return
        self._value = value
        self.update()
        if emit:
            self.valueChanged.emit(value)

    def _fraction(self) -> float:
        return (self._value - self.minimum) / (self.maximum - self.minimum)

    def _nudge(self, fraction: float) -> None:
        self.setValue(self._value + fraction * (self.maximum - self.minimum), emit=True)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_y = event.position().y()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_y is None:
            return
        y = event.position().y()
        fine = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        self._nudge((self._drag_y - y) / (DRAG_PX * (FINE if fine else 1)))
        self._drag_y = y

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_y is not None:
            self._drag_y = None
            self.released.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.setValue(self.default, emit=True)
        self.released.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        notches = event.angleDelta().y() / 120
        fine = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        self._nudge(notches / (WHEEL_STEPS * (FINE if fine else 1)))
        event.accept()

    def _render_body(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pixmap = QPixmap(self.size() * dpr)
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, r = self._center(), self._radius()
        disc = QPainterPath()
        disc.addEllipse(c, r, r)
        scribble_fill(p, disc, Paint.BLACK, self._seed, bleed=1.0)
        p.setPen(ink(2))
        wobbly_circle(p, c, r, self._seed + 1, amp=0.6)
        p.end()
        return pixmap

    def _center(self) -> QPointF:
        return QPointF(self.width() / 2, self.height() / 2)

    def _radius(self) -> float:
        return min(self.width(), self.height()) / 2 - 3

    def paintEvent(self, event: QPaintEvent) -> None:
        if self.skin is not None:
            self._paint_skin()
            return
        if self._cache is None or self._cache.devicePixelRatio() != self.devicePixelRatioF():
            self._cache = self._render_body()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        angle = math.radians(-SWEEP + 2 * SWEEP * self._fraction())
        c = self._center()
        tip = c + QPointF(math.sin(angle), -math.cos(angle)) * (self._radius() - 2)
        p.setPen(ink(2.5, Paint.WHITE))
        wobbly_line(p, c, tip, self._seed + 2, amp=0.4)

    def _paint_skin(self) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        c, size = self._center(), min(self.width(), self.height())
        angle = -SWEEP + 2 * SWEEP * self._fraction()
        p.setTransform(QTransform().translate(c.x(), c.y()).rotate(angle))
        p.drawPixmap(QRectF(-size / 2, -size / 2, size, size), self.skin, QRectF(self.skin.rect()))
