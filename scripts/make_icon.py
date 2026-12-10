"""Draws the app icon with the same "Paint" strokes as the app (a little orange pedal with a
knob, a red LED and a blue wave) and saves ``assets/icon.png`` and ``assets/icon.ico``.

    python scripts/make_icon.py
"""

from __future__ import annotations

import math
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication

from dawvas.ui.tosco import Paint, circle_path, ink, rect_path, scribble_fill

ASSETS = Path(__file__).resolve().parents[1] / "src" / "dawvas" / "assets"
SIZE = 256


def _disc(center: QPointF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(center, radius, radius)
    return path


def draw(size: int = SIZE) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / SIZE, size / SIZE)
    body = QRectF(40, 18, 176, 220)
    scribble_fill(p, body, Paint.ORANGE, seed=3, bleed=3.0)
    p.setPen(ink(9))
    p.strokePath(rect_path(body, 7, amp=3.0), p.pen())

    knob = QPointF(128, 84)
    scribble_fill(p, _disc(knob, 34), Paint.WHITE, seed=5)
    p.setPen(ink(8))
    p.strokePath(circle_path(knob, 34, 11, amp=3.0), p.pen())
    angle = math.radians(-50)  # the pointer
    p.drawLine(knob, knob + QPointF(26 * math.sin(angle), -26 * math.cos(angle)))

    led = QPointF(186, 44)
    scribble_fill(p, _disc(led, 11), Paint.RED, seed=9)
    p.setPen(ink(5))
    p.strokePath(circle_path(led, 11, 13), p.pen())

    wave = QPainterPath(QPointF(62, 172))
    for i in range(1, 49):  # a wave that grows and fades, hand drawn
        x = 62 + i * 2.75
        env = math.sin(math.pi * i / 48)
        wave.lineTo(QPointF(x, 172 - 34 * env * math.sin(i * 0.9)))
    p.setPen(ink(9, Paint.BLUE))
    p.drawPath(wave)
    p.end()
    return image


def main() -> None:
    _app = QApplication([])
    image = draw()
    ASSETS.mkdir(parents=True, exist_ok=True)
    image.save(str(ASSETS / "icon.png"))
    image.save(str(ASSETS / "icon.ico"))  # Qt's ICO writer: one 256 px image, Windows scales
    print(f"saved {ASSETS / 'icon.png'} and icon.ico")


if __name__ == "__main__":
    main()
