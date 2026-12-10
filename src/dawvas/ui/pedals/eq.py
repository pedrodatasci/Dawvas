"""The EQ 8 pedal: a wide body with the curve and one numbered handle per band.

Drag a handle: frequency (sideways) and gain (up/down; cuts and the notch only move
sideways). Mouse wheel on a handle: Q. Double click: band on/off. Right click on a handle:
its type (the rest of the menu is the rack's). The little numbered boxes switch bands on/off.

The body, grid and labels are painted once into a pixmap; a change repaints the curve.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QCursor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import QMenu, QToolTip, QWidget

from dawvas.fx.eq import BANDS, GAIN_TYPES, TYPES, band_specs, response, switches
from dawvas.model.project import FxSlot
from dawvas.ui.pedals.footswitch import Footswitch
from dawvas.ui.pedals.pedal import DRAG_THRESHOLD, SIZE
from dawvas.ui.tosco import Paint, hand_font, ink, scribble_fill, wobbly_circle, wobbly_rect

EQ_SIZE = QSize(440, SIZE.height())
SCREEN = QRectF(16, 30, EQ_SIZE.width() - 32, 148)
LED = QPointF(26, 16)
TITLE = QRectF(14, 188, 92, 40)
BOX = 24  # the band on/off boxes
BOXES_X = 122
DB = 18.0  # the screen shows +-DB
F_LO, F_HI = 20.0, 20000.0
RADIUS = 9
COLORS = (
    Paint.RED,
    Paint.ORANGE,
    Paint.YELLOW,
    Paint.GREEN,
    Paint.TURQUOISE,
    Paint.INDIGO,
    Paint.PURPLE,
    Paint.BROWN,
)
CURVE_POINTS = 160
RATE = 48000  # only for drawing the curve


def x_of(freq: float) -> float:
    return SCREEN.left() + math.log(freq / F_LO) / math.log(F_HI / F_LO) * SCREEN.width()


def freq_of(x: float) -> float:
    norm = min(max((x - SCREEN.left()) / SCREEN.width(), 0.0), 1.0)
    return F_LO * (F_HI / F_LO) ** norm


def y_of(db: float) -> float:
    return SCREEN.center().y() - min(max(db, -DB), DB) / DB * SCREEN.height() / 2


def box_rect(band: int) -> QRectF:
    return QRectF(BOXES_X + band * (BOX + 6), 196, BOX, BOX)


class EqWidget(QWidget):
    params_changed = Signal(object, dict)  # slot, {name: value}
    bypass_clicked = Signal(object)  # slot
    dragged = Signal(object, QPoint)  # self, global position (reordering)
    dropped = Signal(object, QPoint)

    def __init__(self, slot: FxSlot, effect: type, seed: int, parent=None) -> None:
        super().__init__(parent)
        self.slot, self.effect, self._seed = slot, effect, seed
        self._cache: QPixmap | None = None
        self._band: int | None = None  # the handle being dragged
        self._press: QPoint | None = None  # pressed on the body (maybe to reorder)
        self._dragging = False
        self.setFixedSize(EQ_SIZE)
        self.setMouseTracking(True)
        self.footswitch = Footswitch(46, seed + 50, self)
        self.footswitch.move(EQ_SIZE.width() - 62, EQ_SIZE.height() - 56)
        self.footswitch.clicked.connect(lambda: self.bypass_clicked.emit(self.slot))
        self.sync()

    # --- model -> widget ----------------------------------------------------------------------

    def sync(self) -> None:
        self.update()

    def set_busy(self, busy: float | None) -> None:
        """Only cleaners get busy."""

    def value(self, band: int, key: str) -> float:
        if key == "on":
            return float(switches(self.slot.params)[band][0])
        if key == "type":
            return float(switches(self.slot.params)[band][1])
        spec = next(s for s in band_specs(band) if s.name == f"b{band + 1}_{key}")
        return self.slot.params.get(spec.name, spec.default)

    def handle_pos(self, band: int) -> QPointF:
        kind = int(self.value(band, "type"))
        gain = self.value(band, "gain") if kind in GAIN_TYPES else 0.0
        return QPointF(x_of(self.value(band, "freq")), y_of(gain))

    def band_at(self, pos: QPointF) -> int | None:
        """The handle under ``pos`` (the closest, if they overlap)."""
        best, distance = None, RADIUS + 4.0
        for band in range(BANDS):
            d = math.dist(
                (pos.x(), pos.y()), (self.handle_pos(band).x(), self.handle_pos(band).y())
            )
            if d <= distance:
                best, distance = band, d
        return best

    # --- edits --------------------------------------------------------------------------------

    def _emit(self, band: int, **values: float) -> None:
        self.params_changed.emit(self.slot, {f"b{band + 1}_{k}": v for k, v in values.items()})

    def _tip(self, band: int) -> str:
        freq, gain, q = (self.value(band, k) for k in ("freq", "gain", "q"))
        kind = int(self.value(band, "type"))
        text = f"{band + 1}: {TYPES[kind]}, {band_specs(band)[0].text(freq)}"
        if kind in GAIN_TYPES:
            text += f", {gain:+.1f} dB"
        if kind not in (0, 7):  # the 48 dB cuts have no Q
            text += f", Q {q:.2f}"
        return text if self.value(band, "on") else text + " (desligada)"

    def menu_items(self, menu: QMenu, pos: QPoint) -> None:
        """The rack's right-click menu: a handle's type and switch go on top."""
        band = self.band_at(QPointF(pos))
        if band is None:
            return
        title = menu.addAction(f"Banda {band + 1}")
        title.setEnabled(False)
        on = menu.addAction("Ligada", lambda: self._emit(band, on=1.0 - self.value(band, "on")))
        on.setCheckable(True)
        on.setChecked(bool(self.value(band, "on")))
        current = int(self.value(band, "type"))
        for kind, name in enumerate(TYPES):
            action = menu.addAction(name, lambda k=kind: self._emit(band, type=float(k), on=1.0))
            action.setCheckable(True)
            action.setChecked(kind == current)
        menu.addAction("Zerar ganho", lambda: self._emit(band, gain=0.0))
        menu.addSeparator()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        for band in range(BANDS):
            if box_rect(band).contains(pos):
                self._emit(band, on=1.0 - self.value(band, "on"))
                return
        self._band = self.band_at(pos)
        if self._band is None:
            self._press, self._dragging = event.globalPosition().toPoint(), False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._band is not None:
            band, pos = self._band, event.position()
            freq = round(freq_of(pos.x()), 1)
            if int(self.value(band, "type")) in GAIN_TYPES:
                gain = (SCREEN.center().y() - pos.y()) / (SCREEN.height() / 2) * DB
                spec = band_specs(band)[1]
                self._emit(band, freq=freq, gain=round(spec.clamp(gain), 1))
            else:
                self._emit(band, freq=freq)
            QToolTip.showText(QCursor.pos(), self._tip(band), self)
            return
        if self._press is None:
            band = self.band_at(event.position())
            self.setToolTip("" if band is None else self._tip(band))
            return
        pos = event.globalPosition().toPoint()
        if not self._dragging and (pos - self._press).manhattanLength() < DRAG_THRESHOLD:
            return
        self._dragging = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.dragged.emit(self, pos)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self.dropped.emit(self, event.globalPosition().toPoint())
        self._band, self._press, self._dragging = None, None, False
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """On a handle: on/off. On a box: the second click of a quick pair."""
        band = self.band_at(event.position())
        if band is None:
            band = next((b for b in range(BANDS) if box_rect(b).contains(event.position())), None)
        if band is not None:
            self._emit(band, on=1.0 - self.value(band, "on"))

    def wheelEvent(self, event: QWheelEvent) -> None:
        band = self.band_at(event.position())
        if band is None:
            event.ignore()  # the rack scrolls
            return
        spec = band_specs(band)[2]
        steps = event.angleDelta().y() / 120
        q = spec.clamp(self.value(band, "q") * 1.15**steps)
        self._emit(band, q=round(q, 2))
        QToolTip.showText(QCursor.pos(), self._tip(band), self)

    # --- painting -----------------------------------------------------------------------------

    def _render_body(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        pixmap = QPixmap(self.size() * dpr)
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        seed = self._seed
        body = QRectF(4, 4, EQ_SIZE.width() - 8, EQ_SIZE.height() - 8)
        scribble_fill(p, body, Paint.LAVENDER, seed, bleed=2.0)
        p.setPen(ink(3))
        wobbly_rect(p, body, seed + 1)
        scribble_fill(p, SCREEN, Paint.WHITE, seed + 2, bleed=1.2)
        p.setFont(hand_font(7))
        for freq, label in ((100, "100"), (1000, "1k"), (10000, "10k")):
            x = x_of(freq)
            p.setPen(ink(1, Paint.SILVER))
            p.drawLine(QPointF(x, SCREEN.top() + 2), QPointF(x, SCREEN.bottom() - 2))
            p.setPen(Paint.GRAY)
            p.drawText(QRectF(x + 2, SCREEN.bottom() - 13, 30, 12), label)
        for db in (-12, -6, 0, 6, 12):
            y = y_of(db)
            p.setPen(ink(1.5 if db == 0 else 1, Paint.GRAY if db == 0 else Paint.SILVER))
            p.drawLine(QPointF(SCREEN.left() + 2, y), QPointF(SCREEN.right() - 2, y))
            p.setPen(Paint.GRAY)
            p.drawText(QRectF(SCREEN.left() + 3, y - 12, 30, 12), f"{db:+d}" if db else "0 dB")
        p.setPen(ink(2))
        wobbly_rect(p, SCREEN, seed + 3, amp=0.8)
        p.setFont(hand_font(8))
        p.setPen(Paint.BLACK)
        hint = "arraste: freq/ganho · roda: Q · 2 cliques: liga · direito: tipo"
        p.drawText(QRectF(44, 6, SCREEN.right() - 44, 22), Qt.AlignmentFlag.AlignVCenter, hint)
        scribble_fill(p, TITLE, Paint.WHITE, seed + 5, bleed=1.2)
        p.setPen(ink(2))
        wobbly_rect(p, TITLE, seed + 6, amp=0.8)
        p.setFont(hand_font(15, bold=True))
        p.drawText(TITLE, Qt.AlignmentFlag.AlignCenter, self.effect.title)
        p.end()
        return pixmap

    def _curve(self) -> QPolygonF:
        freqs = np.geomspace(F_LO, F_HI, CURVE_POINTS)
        db = response(self.slot.params, freqs, RATE)
        return QPolygonF([QPointF(x_of(f), y_of(d)) for f, d in zip(freqs, db, strict=True)])

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._cache is None or self._cache.devicePixelRatio() != self.devicePixelRatioF():
            self._cache = self._render_body()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dot = QPainterPath()
        dot.addEllipse(LED, 6, 6)
        p.fillPath(dot, Paint.DARK_RED if self.slot.bypass else Paint.RED)
        p.setPen(ink(2))
        p.drawPath(dot)
        p.save()
        p.setClipRect(SCREEN.adjusted(2, 2, -2, -2))
        p.setPen(ink(2.5, Paint.GRAY if self.slot.bypass else Paint.BLACK))
        p.drawPolyline(self._curve())
        p.setFont(hand_font(8, bold=True))
        for band in range(BANDS):
            on = bool(self.value(band, "on"))
            center = self.handle_pos(band)
            disc = QPainterPath()
            disc.addEllipse(center, RADIUS, RADIUS)
            p.fillPath(disc, COLORS[band] if on else Paint.WHITE)
            p.setPen(ink(1.5, Paint.BLACK if on else Paint.GRAY))
            wobbly_circle(p, center, RADIUS, self._seed + 20 + band, amp=0.5)
            p.drawText(
                QRectF(center.x() - 9, center.y() - 9, 18, 18),
                Qt.AlignmentFlag.AlignCenter,
                str(band + 1),
            )
        p.restore()
        p.setFont(hand_font(9, bold=True))
        for band in range(BANDS):
            on = bool(self.value(band, "on"))
            box = box_rect(band)
            p.fillRect(box, COLORS[band] if on else Paint.WHITE)
            p.setPen(ink(2, Paint.BLACK if on else Paint.GRAY))
            p.drawRect(box)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, str(band + 1))
