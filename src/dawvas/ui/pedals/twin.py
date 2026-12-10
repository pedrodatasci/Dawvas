"""MÉDICO & MONSTRO on the board: one wide pedal in two halves (the doctor in a white coat,
the monster in purple), each with its knobs, its LED and its own footswitch.

A footswitch flips that side's ``a_on`` / ``b_on`` param (one undo step, like a knob); the
pedal's own bypass is not used.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QPixmap

from dawvas.model.project import FxSlot
from dawvas.ui.pedals.footswitch import Footswitch
from dawvas.ui.pedals.pedal import SIZE, PedalWidget, skin
from dawvas.ui.tosco import (
    Paint,
    hand_font,
    ink,
    scribble_fill,
    wobbly_circle,
    wobbly_line,
    wobbly_rect,
)

HALF_KNOBS = 3  # MÉDICO's knobs come first in SPECS, then MONSTRO's
COATS = (Paint.WHITE, Paint.PURPLE)
INK = (Paint.BLACK, Paint.WHITE)
NAMES_Y = 104


class TwinDriveWidget(PedalWidget):
    def __init__(self, slot: FxSlot, effect: type, seed: int, parent=None) -> None:
        super().__init__(slot, effect, seed, parent)
        self.split = self.width() / len(effect.SPECS) * HALF_KNOBS
        centers = (self.split / 2, (self.split + self.width()) / 2)
        self.leds = [QPointF(x, 16) for x in centers]
        self.footswitch.hide()  # one per side instead
        self.switches = []
        for i, ((name, side), x) in enumerate(zip(effect.SIDES, centers, strict=True)):
            switch = Footswitch(46, seed + 60 + i, self)
            switch.move(round(x - 23), SIZE.height() - 62)
            switch.setToolTip(f"Liga / desliga o {side}")
            switch.clicked.connect(lambda n=name: self._flip(n))
            self.switches.append(switch)

    def _flip(self, name: str) -> None:
        on = self.slot.params.get(name, self.effect.EXTRA[name])
        self.params_changed.emit(self.slot, {name: 0.0 if on else 1.0})

    def _led_rect(self) -> QRect:
        return QRect(0, 6, self.width(), 21)

    def _render_body(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pixmap = QPixmap(self.size() * dpr)
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(4, 4, self.width() - 8, SIZE.height() - 8)
        image = skin(self.slot.kind)
        if image is not None:
            p.drawPixmap(body, image, QRectF(image.rect()))
            p.end()
            return pixmap
        seed, split = self._seed, self.split
        halves = (QRectF(body.left(), body.top(), split - body.left(), body.height()),
                  QRectF(split, body.top(), body.right() - split, body.height()))  # fmt: skip
        for i, half in enumerate(halves):
            scribble_fill(p, half, COATS[i], seed + 10 * i, bleed=2.0)
        p.setPen(ink(3))
        wobbly_rect(p, body, seed + 1)
        wobbly_line(p, QPointF(split, body.top()), QPointF(split, body.bottom()), seed + 3)
        p.setPen(ink(1.5))
        for i, corner in enumerate((QPointF(14, 14), QPointF(body.right() - 10, 14))):
            wobbly_circle(p, corner, 3.5, seed + 4 + i)
        specs = len(self.effect.SPECS)
        self._paint_labels(p, range(HALF_KNOBS), INK[0])
        self._paint_labels(p, range(HALF_KNOBS, specs), INK[1])
        for i, ((_, side), half) in enumerate(zip(self.effect.SIDES, halves, strict=True)):
            box = QRectF(half.left() + 14, NAMES_Y, half.width() - 28, 34)
            self._paint_title(p, box, side, seed + 20 + 2 * i)
        amp = QPointF(split, NAMES_Y + 17)  # "&" on the seam between the two names
        disc = QPainterPath()
        disc.addEllipse(amp, 12, 12)
        scribble_fill(p, disc, Paint.WHITE, seed + 30, bleed=1.0)
        p.setPen(ink(2))
        wobbly_circle(p, amp, 12, seed + 31)
        p.setPen(Paint.BLACK)
        p.setFont(hand_font(12, bold=True))
        p.drawText(QRectF(amp.x() - 12, amp.y() - 12, 24, 24), Qt.AlignmentFlag.AlignCenter, "&")
        p.end()
        return pixmap

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._cache is None or self._cache.devicePixelRatio() != self.devicePixelRatioF():
            self._cache = self._render_body()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        if not event.rect().intersects(self._led_rect()):
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for (name, _), led in zip(self.effect.SIDES, self.leds, strict=True):
            dot = QPainterPath()
            dot.addEllipse(led, 6, 6)
            on = self.slot.params.get(name, self.effect.EXTRA[name])
            p.fillPath(dot, Paint.RED if on else Paint.DARK_RED)
            p.setPen(ink(2))
            p.drawPath(dot)
