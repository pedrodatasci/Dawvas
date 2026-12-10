"""Turns per-column min/max into a flat, aliased waveform image (numpy, no Python loops)."""

from __future__ import annotations

import numpy as np
from PySide6.QtGui import QColor, QImage


def waveform_image(lo: np.ndarray, hi: np.ndarray, height: int, color: QColor) -> QImage:
    """One pixel column per entry; amplitude 1.0 reaches the top/bottom edge."""
    columns = len(lo)
    mid = (height - 1) / 2.0
    top = np.floor(mid - np.clip(hi, -1.0, 1.0) * mid)
    bottom = np.ceil(mid - np.clip(lo, -1.0, 1.0) * mid)
    rows = np.arange(height, dtype=np.float32)[:, None]
    mask = (rows >= top) & (rows <= bottom)
    pixels = np.where(mask, np.uint32(color.rgba()), np.uint32(0)).astype(np.uint32)
    image = QImage(pixels.data, columns, height, columns * 4, QImage.Format.Format_ARGB32)
    return image.copy()  # detach from the numpy buffer
