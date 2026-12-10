"""The tuner editor's piano roll: what was sung, the notes found in it, and where each goes.

Lanes are the semitones on the band's tuning (the scale's lit up). The sung pitch is the gray
line, what will be heard the blue one. Each note is a block where it will sound: green when
it stays, orange when moved (a thin line shows where it was sung), gray outline when it is
left alone. Drag a block up/down to choose its note, double click to leave it alone (or
back), right click for "automático". Wheel scrolls, Ctrl+wheel zooms, a click elsewhere
moves the playhead.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QWheelEvent
from PySide6.QtWidgets import QMenu, QToolTip, QWidget

from dawvas.clean import pitch
from dawvas.clean.notes import AUTO, LEAVE, MIN_NOTE, Note, semitones
from dawvas.clean.tuner import Plan
from dawvas.fx.params import NOTE_NAMES
from dawvas.model.pedals import TURN
from dawvas.ui.tosco import Paint, hand_font, ink

KEYS_W = 52  # the note names on the left
FRAME_S = pitch.HOP / pitch.RATE
LIT = QColor(255, 255, 230)  # a lane of the scale
DIM = QColor(222, 222, 222)
MOVED = Paint.ORANGE
KEPT = Paint.GREEN
HEARD = Paint.BLUE


def note_name(midi: float) -> str:
    n = round(midi)
    return f"{NOTE_NAMES[n % 12]}{n // 12 - 1}"


@dataclass(slots=True)
class Part:
    """One clip of the track, as the tuner sees it."""

    source_id: str
    offset_s: float  # timeline time of the source's first sample
    span: tuple[float, float]  # the clip on the timeline (s)
    plan: Plan


class PitchView(QWidget):
    changed = Signal(dict, str)  # {"n:<source>:<frame>": midi | LEAVE | AUTO}, undo text
    seek = Signal(float)  # timeline seconds

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.parts: list[Part] = []
        self.scale_notes: set[int] = set(range(12))
        self.reference = 0.0  # semitones
        self.low, self.high = 48, 72  # MIDI range shown
        self.scroll = 0.0  # seconds at the left edge
        self.zoom = 80.0  # pixels per second
        self.playhead = 0.0
        self._drag: tuple[Part, Note, float] | None = None  # part, note, target being set
        self.setMouseTracking(True)
        self.setMinimumSize(500, 260)

    # --- data ---------------------------------------------------------------------------------

    def set_parts(self, parts: list[Part], scale_notes: list[int], reference: float) -> None:
        self.parts, self.scale_notes, self.reference = parts, set(scale_notes), reference
        sung = np.concatenate([semitones(p.plan.f0) for p in parts] or [np.array([np.nan])])
        if np.any(~np.isnan(sung)):
            self.low = int(np.floor(np.nanpercentile(sung, 1))) - 3
            self.high = int(np.ceil(np.nanpercentile(sung, 99))) + 3
        self.update()

    def set_playhead(self, seconds: float) -> None:
        old = self.x_of(self.playhead)
        self.playhead = seconds
        new = self.x_of(seconds)
        for x in (old, new):
            self.update(int(x) - 3, 0, 7, self.height())

    # --- geometry -----------------------------------------------------------------------------

    @property
    def lane(self) -> float:
        return max(self.height() / (self.high - self.low + 1), 6.0)

    def x_of(self, seconds: float) -> float:
        return KEYS_W + (seconds - self.scroll) * self.zoom

    def time_of(self, x: float) -> float:
        return self.scroll + (x - KEYS_W) / self.zoom

    def y_of(self, midi: float) -> float:
        return (self.high + 0.5 - (midi - self.reference)) * self.lane

    def midi_of(self, y: float) -> float:
        return self.high + 0.5 - y / self.lane + self.reference

    def note_rect(self, part: Part, note: Note, at: float) -> QRectF:
        x0 = self.x_of(part.offset_s + note.start * FRAME_S)
        x1 = self.x_of(part.offset_s + note.end * FRAME_S)
        h = self.lane * 0.7
        return QRectF(x0, self.y_of(at) - h / 2, max(x1 - x0, 2.0), h)

    def blocks(self):
        """(part, note, where it will sound, its target or None) for every held note."""
        for part in self.parts:
            for note, goal in zip(part.plan.notes, part.plan.goals, strict=True):
                start = part.offset_s + note.start * FRAME_S
                if note.end - note.start < MIN_NOTE or not part.span[0] <= start < part.span[1]:
                    continue
                at = note.center + float(np.median(part.plan.semis[note.start : note.end]))
                yield part, note, at, goal

    def block_at(self, pos: QPointF):
        for part, note, at, goal in self.blocks():
            if self.note_rect(part, note, at).adjusted(-2, -3, 2, 3).contains(pos):
                return part, note, at, goal
        return None

    # --- painting -----------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.fillRect(event.rect(), Paint.WHITE)
        lane, w = self.lane, self.width()
        p.setFont(hand_font(max(min(lane * 0.6, 10), 6)))
        for midi in range(self.low, self.high + 1):
            y = self.y_of(midi + self.reference) - lane / 2
            lit = midi % 12 in self.scale_notes
            p.fillRect(QRectF(KEYS_W, y, w - KEYS_W, lane), LIT if lit else DIM)
            p.setPen(ink(1, Paint.SILVER))
            p.drawLine(QPointF(KEYS_W, y), QPointF(w, y))
            p.setPen(Paint.BLACK if lit else Paint.GRAY)
            p.drawText(
                QRectF(2, y, KEYS_W - 6, lane), Qt.AlignmentFlag.AlignVCenter, note_name(midi)
            )
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipRect(QRectF(KEYS_W, 0, w - KEYS_W, self.height()))
        for part in self.parts:
            self._curve(p, part, 0.0, ink(1.5, Paint.GRAY))
            self._curve(p, part, 1.0, ink(2, HEARD))
        for part, note, at, goal in self.blocks():
            rect = self.note_rect(part, note, at)
            moved = goal is not None and abs(at - note.center) > 0.005
            if moved:
                p.setPen(ink(1, Paint.BLACK))
                p.drawLine(QPointF(rect.center().x(), self.y_of(note.center)), rect.center())
            path = QPainterPath()
            path.addRoundedRect(rect, 3, 3)
            if goal is not None:
                p.fillPath(path, MOVED if moved else KEPT)
            p.setPen(ink(1.5, Paint.BLACK if goal is not None else Paint.GRAY))
            p.drawPath(path)
        p.setPen(ink(2, Paint.RED))
        x = self.x_of(self.playhead)
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _curve(self, p: QPainter, part: Part, heard: float, pen) -> None:
        """The pitch line of one clip, only where it is sung and visible."""
        midi = semitones(part.plan.f0) + heard * part.plan.semis
        t = part.offset_s + np.arange(len(midi)) * FRAME_S
        lo, hi = max(self.scroll, part.span[0]), min(self.time_of(self.width()), part.span[1])
        shown = (t >= lo) & (t <= hi) & ~np.isnan(midi)
        p.setPen(pen)
        step = max(1, int(1 / (self.zoom * FRAME_S)))  # about one point per pixel
        for a, b in _spans(shown):
            xs, ys = self.x_of(t[a:b:step]), self.y_of(midi[a:b:step])
            path = QPainterPath(QPointF(xs[0], ys[0]))
            for x, y in zip(xs[1:], ys[1:], strict=True):
                path.lineTo(x, y)
            p.drawPath(path)

    # --- editing ------------------------------------------------------------------------------

    def _key(self, part: Part, note: Note) -> str:
        return f"n:{part.source_id}:{note.key_frame}"

    def mousePressEvent(self, event: QMouseEvent) -> None:
        hit = self.block_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton:
            if hit is None:
                if event.position().x() > KEYS_W:
                    self.seek.emit(max(self.time_of(event.position().x()), 0.0))
                return
            part, note, at, _ = hit
            self._drag = (part, note, at)
        elif event.button() == Qt.MouseButton.RightButton and hit is not None:
            part, note, _, _ = hit
            menu = QMenu(self)
            sung = note.center - self.reference  # on the band's tuning
            label = f"Cantado: {note_name(sung)} ({(sung - round(sung)) * 100:+.0f} cents)"
            menu.addAction(label).setEnabled(False)
            menu.addAction(
                "Automático (nota da escala)",
                lambda: self._set(part, note, AUTO, "Nota automática"),
            )
            menu.addAction(
                "Não corrigir esta nota", lambda: self._set(part, note, LEAVE, "Não corrigir nota")
            )
            menu.exec(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            hit = self.block_at(event.position())
            self.setCursor(Qt.CursorShape.SizeVerCursor if hit else Qt.CursorShape.ArrowCursor)
            return
        part, note, _ = self._drag
        target = round(self.midi_of(event.position().y()) - self.reference)
        if target != self._drag[2]:
            self._drag = (part, note, target)
            self._set(part, note, float(target), TURN)  # one step per drag, like a knob
            QToolTip.showText(event.globalPosition().toPoint(), note_name(target), self)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        hit = self.block_at(event.position())
        if hit is not None:
            part, note, _, goal = hit
            if goal is None:
                self._set(part, note, AUTO, "Corrigir nota")
            else:
                self._set(part, note, LEAVE, "Não corrigir nota")

    def _set(self, part: Part, note: Note, value: float, text: str) -> None:
        self.changed.emit({self._key(part, note): value}, text)

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            at = self.time_of(event.position().x())
            self.zoom = min(max(self.zoom * 1.25**steps, 15.0), 1200.0)
            self.scroll = max(at - (event.position().x() - KEYS_W) / self.zoom, 0.0)
        else:
            self.scroll = max(self.scroll - steps * 120 / self.zoom, 0.0)
        self.update()


def _spans(mask: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return [(a, b) for a, b in zip(edges[::2], edges[1::2], strict=True) if b - a > 1]
