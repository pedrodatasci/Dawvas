"""A floor pedal: hand-drawn body, 3 or 4 knobs, LED, footswitch, and maybe a switch key (the
ECO DIGITAL's sync, the cleaner's "ouvir"). An offline pedal shows "limpando..." (or
"afinando...") while it works.

The body (or ``assets/skins/<pedal>.png`` if someone drew one in Paint) is painted once into a
pixmap; afterwards only the knobs and the LED repaint. Dragging the body sideways asks the
rack to reorder.
"""

from __future__ import annotations

import functools
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QCursor,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtWidgets import QPushButton, QToolTip, QWidget

from dawvas.fx.params import NOTE_NAMES
from dawvas.model.project import FxSlot
from dawvas.ui.pedals.footswitch import Footswitch
from dawvas.ui.pedals.knob import Knob
from dawvas.ui.tosco import Paint, hand_font, ink, scribble_fill, wobbly_circle, wobbly_rect

SKINS = Path(__file__).resolve().parents[2] / "assets" / "skins"
SIZE = QSize(156, 240)
BODY = {
    "drive": Paint.ORANGE,
    "delay": Paint.INDIGO,
    "reverb": Paint.GREEN,
    "compressor": Paint.LAVENDER,
    "voice_clean": Paint.YELLOW,
    "guitar_clean": Paint.BROWN,
    "tuner": Paint.TURQUOISE,
}
SWITCH_TIPS = {
    "sync": "Sincronizar o tempo com o BPM do projeto",
    "mode": "Tipo de reverb: salão (sala grande), placa (denso, brilhante) ou mola (de amp)",
    "listen": "Ouvir só o que a limpeza está tirando (para ajustar os knobs)",
    "scale": "Escala: maior, menor ou cromática (qualquer nota). 2 cliques no pedal: editor",
}
KNOB = 40
KNOB_Y = 30
KNOB_SPACE = 48  # each knob's share of the width: 4 knobs make a wider pedal (ECO DIGITAL)
LABEL_PT = 8  # the names under the knobs (a long one widens the pedal: COMPRESSÃO)
DRAG_THRESHOLD = 6


@functools.cache
def skin(name: str) -> QPixmap | None:
    path = SKINS / f"{name}.png"
    return QPixmap(str(path)) if path.is_file() else None


class PedalWidget(QWidget):
    params_changed = Signal(object, dict)  # slot, {name: value}
    bypass_clicked = Signal(object)  # slot
    dragged = Signal(object, QPoint)  # self, global position
    dropped = Signal(object, QPoint)
    opened = Signal(object)  # slot: a double click (the tuner opens its editor)

    def __init__(self, slot: FxSlot, effect: type, seed: int, parent=None) -> None:
        """``effect``: the pedal's class (an Effect or a cleaner: kind, title, SPECS, SWITCH)."""
        super().__init__(parent)
        self.slot, self.effect, self._seed = slot, effect, seed
        self.busy: float | None = None
        self._cache: QPixmap | None = None
        self._press: QPoint | None = None
        self._dragging = False
        label = QFontMetrics(hand_font(LABEL_PT, bold=True))
        space = max([KNOB_SPACE] + [label.horizontalAdvance(s.label) + 8 for s in effect.SPECS])
        width = max(SIZE.width(), round(space * len(effect.SPECS)) + 12)
        self.setFixedSize(width, SIZE.height())
        self.led = QPointF(width / 2, 16)
        self.title_rect = QRectF(18, 104, width - 36, 34)
        self.knobs: dict[str, Knob] = {}
        step = width / len(effect.SPECS)
        for i, spec in enumerate(effect.SPECS):
            default = spec.to_norm(spec.default)
            knob = Knob(0.0, 1.0, default, KNOB, seed + 7 * i, self, skin("knob"))
            knob.move(round(step * (i + 0.5) - KNOB / 2), KNOB_Y)
            knob.valueChanged.connect(lambda v, s=spec, k=knob: self._turned(s, k, v))
            self.knobs[spec.name] = knob
        self.footswitch = Footswitch(46, seed + 50, self)
        self.footswitch.move((width - 46) // 2, SIZE.height() - 62)
        self.footswitch.clicked.connect(lambda: self.bypass_clicked.emit(self.slot))
        self.switch_button: QPushButton | None = None
        if effect.SWITCH is not None:
            self.switch_button = QPushButton(self)
            self.switch_button.setGeometry(28, 144, width - 56, 24)
            self.switch_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.switch_button.setStyleSheet(
                "QPushButton { border: 2px solid black; background: white; }"
            )
            self.switch_button.setToolTip(SWITCH_TIPS.get(effect.SWITCH[0], ""))
            self.switch_button.clicked.connect(self._next_switch)
        self.sync()

    # --- model -> widget ----------------------------------------------------------------------

    def sync(self) -> None:
        """Shows the slot's values without emitting anything."""
        params = self.slot.params
        for spec in self.effect.SPECS:
            knob = self.knobs[spec.name]
            value = params.get(spec.name, spec.default)
            knob.setValue(spec.to_norm(value))
            knob.setToolTip(f"{spec.label}: {spec.text(value)}")
        if self.switch_button is not None:
            name, label, choices = self.effect.SWITCH
            index = int(params.get(name, 0)) % len(choices)
            text = f"{label}: {choices[index]}"
            if name == "scale" and choices[index] != "cromática":  # the key is part of it
                text = f"{NOTE_NAMES[round(params.get('key', 0.0)) % 12]} {choices[index]}"
            if name == "scale":
                ref = params.get("ref", 0.0)
                self.switch_button.setToolTip(
                    f"{SWITCH_TIPS['scale']}. Afinação da banda: {ref:+.0f} cents "
                    f"(Lá = {440 * 2 ** (ref / 1200):.1f} Hz). Botão direito: detectar tom."
                )
            self.switch_button.setText(text)
            if name == "sync":
                self.knobs["time"].setEnabled(index == 0)  # the BPM sets the time
        self.update(self._led_rect())

    def set_busy(self, busy: float | None) -> None:
        """0..1 while an offline pedal works on this track's files, None when done."""
        if busy != self.busy:
            self.busy = busy
            self.update(self._led_rect().united(self.title_rect.toAlignedRect()))

    def menu_items(self, menu, pos: QPoint) -> None:
        """Items of its own on top of the rack's right-click menu: none (the EQ has some)."""

    def _turned(self, spec, knob: Knob, norm: float) -> None:
        value = spec.from_norm(norm)
        QToolTip.showText(QCursor.pos(), f"{spec.label}: {spec.text(value)}", knob)
        self.params_changed.emit(self.slot, {spec.name: value})

    def _next_switch(self) -> None:
        name, _, choices = self.effect.SWITCH
        index = (int(self.slot.params.get(name, 0)) + 1) % len(choices)
        self.params_changed.emit(self.slot, {name: float(index)})

    # --- painting -----------------------------------------------------------------------------

    def _led_rect(self) -> QRect:
        return QRect(int(self.led.x()) - 9, int(self.led.y()) - 9, 19, 19)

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
        seed = self._seed
        scribble_fill(p, body, BODY.get(self.slot.kind, Paint.SILVER), seed, bleed=2.0)
        p.setPen(ink(3))
        wobbly_rect(p, body, seed + 1)
        p.setPen(ink(1.5))
        for i, corner in enumerate((QPointF(14, 14), QPointF(body.right() - 10, 14))):
            wobbly_circle(p, corner, 3.5, seed + 2 + i)
        text = Paint.WHITE if self.slot.kind == "delay" else Paint.BLACK
        self._paint_labels(p, range(len(self.effect.SPECS)), text)
        self._paint_title(p, self.title_rect, self.effect.title, seed + 5)
        p.end()
        return pixmap

    def _paint_labels(self, p: QPainter, knobs: range, color) -> None:
        """The names under the knobs (indexes ``knobs`` of SPECS), in ``color``."""
        p.setPen(color)
        step = self.width() / len(self.effect.SPECS)
        for i in knobs:
            label = self.effect.SPECS[i].label
            box = QRectF(step * i, KNOB_Y + KNOB + 2, step, 16)
            size = LABEL_PT
            p.setFont(hand_font(size, bold=True))
            while size > 5 and p.fontMetrics().horizontalAdvance(label) > step - 6:
                size -= 1  # never needed by a pedal's own width; a safety net
                p.setFont(hand_font(size, bold=True))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

    def _paint_title(self, p: QPainter, rect: QRectF, text: str, seed: int, size: int = 15) -> None:
        """A name in a white hand-drawn box, shrunk until it fits."""
        scribble_fill(p, rect, Paint.WHITE, seed, bleed=1.2)
        p.setPen(ink(2))
        wobbly_rect(p, rect, seed + 1, amp=0.8)
        p.setFont(hand_font(size, bold=True))
        while size > 8 and p.fontMetrics().horizontalAdvance(text) > rect.width() - 10:
            size -= 1  # LIMPA VIOLÃO
            p.setFont(hand_font(size, bold=True))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._cache is None or self._cache.devicePixelRatio() != self.devicePixelRatioF():
            self._cache = self._render_body()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        if event.rect().intersects(self._led_rect()):
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            dot = QPainterPath()
            dot.addEllipse(self.led, 6, 6)
            lit = Paint.ORANGE if self.busy is not None else Paint.RED
            p.fillPath(dot, Paint.DARK_RED if self.slot.bypass else lit)
            p.setPen(ink(2))
            p.drawPath(dot)
        if self.busy is not None and event.rect().intersects(self.title_rect.toAlignedRect()):
            inner = self.title_rect.adjusted(4, 4, -4, -4)
            p.fillRect(inner, Paint.WHITE)
            p.fillRect(
                QRectF(inner.left(), inner.bottom() - 5, inner.width() * self.busy, 5), Paint.RED
            )
            p.setPen(Paint.BLACK)
            p.setFont(hand_font(11, bold=True))
            doing = "afinando" if self.slot.kind == "tuner" else "limpando"
            p.drawText(inner, Qt.AlignmentFlag.AlignCenter, f"{doing}... {self.busy:.0%}")

    # --- dragging to reorder ----------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press, self._dragging = event.globalPosition().toPoint(), False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is None:
            return
        pos = event.globalPosition().toPoint()
        if not self._dragging and (pos - self._press).manhattanLength() < DRAG_THRESHOLD:
            return
        self._dragging = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.dragged.emit(self, pos)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.opened.emit(self.slot)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self.dropped.emit(self, event.globalPosition().toPoint())
        self._press, self._dragging = None, False
        self.unsetCursor()
