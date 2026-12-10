"""Footswitch: a hand-drawn metal button; a click toggles the pedal on/off."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPixmap
from PySide6.QtWidgets import QWidget

from dawvas.ui.tosco import Paint, ink, scribble_fill, wobbly_circle


class Footswitch(QWidget):
    clicked = Signal()

    def __init__(self, size: int = 44, seed: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._seed = seed
        self._cache: QPixmap | None = None
        self.setFixedSize(QSize(size, size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Liga / desliga")

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()

    def paintEvent(self, event: QPaintEvent) -> None:
        dpr = self.devicePixelRatioF()
        if self._cache is None or self._cache.devicePixelRatio() != dpr:
            self._cache = QPixmap(self.size() * dpr)
            self._cache.setDevicePixelRatio(dpr)
            self._cache.fill(Qt.GlobalColor.transparent)
            p = QPainter(self._cache)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c, r = QPointF(self.width() / 2, self.height() / 2), self.width() / 2 - 3
            disc = QPainterPath()
            disc.addEllipse(c, r, r)
            scribble_fill(p, disc, Paint.SILVER, self._seed, bleed=1.0)
            p.setPen(ink(2.5))
            wobbly_circle(p, c, r, self._seed + 1, amp=0.7)
            p.setPen(ink(2, Paint.GRAY))
            wobbly_circle(p, c, r * 0.55, self._seed + 2, amp=0.5)
            p.end()
        QPainter(self).drawPixmap(0, 0, self._cache)
