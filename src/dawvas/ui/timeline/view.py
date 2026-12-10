"""Timeline state shared by ruler, headers and clip canvas: zoom, scroll, snap and loop."""

from __future__ import annotations

from dataclasses import dataclass

TRACK_H = 80  # fixed in V1
HEADER_W = 220
RULER_H = 34
MIN_FPP = 2.0  # max zoom in: 2 frames per pixel
MAX_FPP = 48000.0 * 2  # max zoom out: 2 seconds per pixel


@dataclass(slots=True)
class TimelineView:
    rate: int
    fpp: float = 480.0  # frames per pixel (100 px per second at 48 kHz)
    left: float = 0.0  # frame at x = 0 of the canvas
    top: int = 0  # vertical scroll, px
    snap: bool = False  # G
    loop: tuple[int, int] | None = None  # loop region in frames (drawn on the ruler)
    loop_on: bool = False  # L

    def x_of(self, frame: float) -> float:
        return (frame - self.left) / self.fpp

    def frame_at(self, x: float) -> float:
        return self.left + x * self.fpp

    def zoom(self, factor: float, anchor_x: float) -> None:
        """Zooms in (factor > 1) or out, keeping the frame under ``anchor_x`` in place."""
        anchor = self.frame_at(anchor_x)
        self.fpp = min(max(self.fpp / factor, MIN_FPP), MAX_FPP)
        self.left = max(0.0, anchor - anchor_x * self.fpp)

    def row_at(self, y: float) -> int:
        return int((y + self.top) // TRACK_H)

    def row_y(self, row: int) -> int:
        return row * TRACK_H - self.top
