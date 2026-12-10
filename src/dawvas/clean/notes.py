"""The notes in a sung pitch curve, and how far each one should move.

A tuner that decides frame by frame flips between two notes whenever the voice sits between
them (the warble). Here the curve is first cut into notes: a Viterbi path over semitones
that pays SWITCH_COST to change note, so vibrato and drift stay inside one note and only a
held change starts a new one. Each note then gets one target, from its centre (the median
of its middle part), and one shift for its whole length: vibrato, scoops and slides keep
their shape, the note just sits on the scale. Short notes (slides between notes) get no
shift of their own; the shift changes in the gap between two notes (a short crossfade).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from dawvas.clean import pitch

SWITCH_COST = 8.0  # in squared semitones: a new note must be held ~50 ms to count
MIN_NOTE = 16  # frames (80 ms): shorter ones are passing notes
CORE = 0.2  # the first and last 20 % of a note (scoop, release) do not set its centre
TAIL = 10  # frames (50 ms): the shift goes on past a phrase (its release)
HOLE = 30  # frames (150 ms): shorter unvoiced holes keep the shift (they are consonants)
# a note sung this close to a semitone (in semitones) was meant: it goes there even when that
# note is outside the scale (a blue note, a passing chromatic note); the scale only decides
# notes really sung between two semitones, which is where a voice goes out of tune
MEANT = 0.25
LEAVE = -1.0  # a manual "target" meaning: do not touch this note
AUTO = -2.0  # ... meaning: back to the scale's choice (the same as no manual target)


@dataclass(frozen=True, slots=True)
class Note:
    start: int  # first frame
    end: int  # one past the last frame
    center: float  # MIDI number (A = 440 Hz), what the voice sang

    @property
    def key_frame(self) -> int:
        """Where a manual target for this note is filed (``n:<frame>`` in the params)."""
        return (self.start + self.end) // 2


def semitones(f0: np.ndarray) -> np.ndarray:
    """MIDI numbers of the voiced frames (A = 440 Hz), NaN where unvoiced."""
    voiced = f0 > 0
    return np.where(voiced, 69 + 12 * np.log2(np.where(voiced, f0, 440.0) / 440.0), np.nan)


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def find_notes(f0: np.ndarray) -> list[Note]:
    midi = semitones(f0)
    notes = []
    for s0, s1 in runs(f0 > 0):
        path = _viterbi(midi[s0:s1])
        cuts = np.flatnonzero(np.diff(path)) + 1
        for a, b in zip(
            np.concatenate([[0], cuts]), np.concatenate([cuts, [s1 - s0]]), strict=True
        ):
            n = b - a
            trim = int(n * CORE) if n >= 10 else 0
            center = float(np.median(midi[s0 + a + trim : s0 + b - trim]))
            notes.append(Note(int(s0 + a), int(s0 + b), center))
    return notes


def _viterbi(midi: np.ndarray) -> np.ndarray:
    """The cheapest semitone for every frame: closeness, plus SWITCH_COST per change."""
    states = np.arange(np.floor(midi.min()) - 1, np.ceil(midi.max()) + 2)
    cost = (midi[:, None] - states[None, :]) ** 2
    total = cost[0].copy()
    back = np.zeros(cost.shape, np.int64)
    for i in range(1, len(midi)):  # one step per 5 ms frame, vectorized over the states
        best = int(np.argmin(total))
        switch = total[best] + SWITCH_COST
        stay = total <= switch
        back[i] = np.where(stay, np.arange(len(states)), best)
        total = np.where(stay, total, switch) + cost[i]
    path = np.empty(len(midi), np.int64)
    path[-1] = int(np.argmin(total))
    for i in range(len(midi) - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    return states[path]


def targets(
    notes: list[Note], scale_notes: list[int], reference: float, overrides: Mapping[int, float]
) -> list[float | None]:
    """Each note's target (MIDI, on the band's tuning ``reference`` in semitones), None for
    "leave it": its own semitone when sung within MEANT of it, else the nearest note of the
    scale. ``overrides``: a key frame -> a MIDI note, LEAVE or AUTO."""
    pcs = np.array(scale_notes, np.float64)
    out: list[float | None] = []
    for note in notes:
        manual = next((v for f, v in overrides.items() if note.start <= f < note.end), AUTO)
        if manual != AUTO:
            out.append(None if manual < 0 else float(round(manual)) + reference)
            continue
        sung = note.center - reference
        if abs(sung - round(sung)) <= MEANT:  # a clear semitone, even outside the scale
            out.append(float(round(sung)) + reference)
            continue
        nearest = pcs + 12 * np.round((sung - pcs) / 12)
        out.append(float(nearest[np.argmin(np.abs(nearest - sung))]) + reference)
    return out


def steps(
    f0: np.ndarray,
    notes: list[Note],
    goals: list[float | None],
    amount: float,
    tolerance_cents: float,
) -> np.ndarray:
    """Semitones to move each frame by: one value per note, held from the middle of the
    gap before it to the middle of the gap after it (passing notes and consonants go with
    the nearest note), TAIL past each phrase, 0 elsewhere. Constant along a note: no
    warble, and each step is rendered with one fixed shift (``shift.py``)."""
    voiced = f0 > 0
    value = np.full(len(f0), np.nan)
    for note, goal in zip(notes, goals, strict=True):
        if goal is None:
            value[note.start : note.end] = 0.0
        elif note.end - note.start >= MIN_NOTE:
            move = goal - note.center
            value[note.start : note.end] = 0.0 if abs(move) * 100 < tolerance_cents else move
    out = np.zeros(len(f0))
    for s0, s1 in runs(voiced | _short_holes(voiced)):  # a phrase
        seg = value[s0:s1]
        known = np.flatnonzero(~np.isnan(seg))
        if known.size == 0:
            continue
        at = np.arange(s1 - s0)
        right = np.clip(np.searchsorted(known, at), 0, known.size - 1)
        left = np.clip(right - 1, 0, known.size - 1)
        nearest = np.where(np.abs(known[left] - at) <= np.abs(known[right] - at), left, right)
        a, b = max(s0 - TAIL, 0), min(s1 + TAIL, len(f0))
        out[s0:s1] = seg[known[nearest]] * amount
        out[a:s0], out[s1:b] = out[s0], out[s1 - 1]
    out[np.abs(out) < 1e-4] = 0.0
    return out


def _short_holes(voiced: np.ndarray) -> np.ndarray:
    hole = np.zeros_like(voiced)
    for s0, s1 in runs(~voiced):
        if s1 - s0 < HOLE and s0 > 0 and s1 < len(voiced):
            hole[s0:s1] = True
    return hole


def frame_times(count: int) -> np.ndarray:
    return pitch.frame_times(count)
