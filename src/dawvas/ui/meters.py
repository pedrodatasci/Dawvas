"""Peak meters: a flat bar in dB that jumps up and falls slowly."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from dawvas.ui.tosco import Paint

FLOOR_DB = -60.0
FALL_DB_PER_S = 20.0
WARN_DB = -6.0
CLIP_DB = -0.5  # red from here: the limiter is working (or the export may clip)


def to_db(peak: float) -> float:
    return 20.0 * math.log10(peak) if peak > 1e-6 else FLOOR_DB


class Falloff:
    """The displayed level: jumps to new peaks, falls FALL_DB_PER_S otherwise."""

    def __init__(self) -> None:
        self.db = FLOOR_DB

    def feed(self, peak: float, dt: float) -> bool:
        """Returns True when the displayed level changed (so it needs a repaint)."""
        new = max(to_db(peak), self.db - FALL_DB_PER_S * dt, FLOOR_DB)
        if abs(new - self.db) < 0.05:
            return False
        self.db = new
        return True


def draw_meter(p: QPainter, rect: QRect, db: float) -> None:
    p.fillRect(rect, Paint.WHITE)
    fraction = (db - FLOOR_DB) / -FLOOR_DB
    if fraction > 0:
        color = Paint.RED if db >= CLIP_DB else Paint.ORANGE if db >= WARN_DB else Paint.BLUE
        p.fillRect(rect.left(), rect.top(), round(rect.width() * fraction), rect.height(), color)
    p.setPen(Paint.BLACK)
    p.drawRect(rect.adjusted(0, 0, -1, -1))


class MeterBar(QWidget):
    """Stand-alone meter (the master's)."""

    def __init__(self, width: int = 140, height: int = 12, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.level = Falloff()
        self.setFixedSize(QSize(width, height))

    def feed(self, peak: float, dt: float) -> None:
        if self.level.feed(peak, dt):
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        draw_meter(QPainter(self), self.rect(), self.level.db)


def feed_meters(peaks: np.ndarray, headers: Sequence, master: MeterBar, dt: float) -> None:
    """Reads the peaks the audio thread raised since the last tick (one per track row, the
    master last), zeroes them, and moves the meters."""
    values = peaks.copy()
    peaks[:] = 0.0
    for i, header in enumerate(headers):
        header.feed_meter(float(values[i]) if i < len(values) - 1 else 0.0, dt)
    master.feed(float(values[-1]) if len(values) else 0.0, dt)
