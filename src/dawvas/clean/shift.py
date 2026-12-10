"""Moves the pitch of a voice by a step curve of semitones with Rubber Band
(``pedalboard.time_stretch``, formants kept, same length, same timing).

The curve is constant along each note (see ``notes.steps``), so every step is rendered with
ONE fixed shift, with a little context on both sides, and crossfaded into the next. Never a
varying shift: pedalboard's varying-pitch path clicks wherever the pitch changes and comes
back a few tens of ms late. Between two notes the shift still glides (a jump of 40+ cents in
the middle of a sung line sounds like a machine): over GLIDE_S, in fixed steps of at most
GLIDE_STEP. Steps of 0 stay the original audio, bit for bit.

Every Rubber Band call costs 50-100 ms before any audio, and a glide makes many short
steps: shifts are rounded to GRID, and all the pieces with the same shift go through one
call, back to back (each with its own context; measured: same spectrum as rendering them
one by one). Each piece is remembered (by its audio and its shift), so moving one note
re-renders only that note.
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict, defaultdict
from collections.abc import Callable

import numpy as np
import pedalboard

PAD_S = 0.05  # context rendered on each side of a step, then dropped
XFADE_S = 0.04  # crossfade from one step to the next, centred on the change
GLIDE_S = 0.1  # from one note's shift to the next's...
GLIDE_STEP = 0.2  # ...in steps of at most this (semitones): close renders crossfade cleanly
GRID = 0.025  # semitones (2.5 cents, half of it at most off): equal shifts share a call
BATCH_S = 3.0  # audio per call: Rubber Band gets slower per second on long buffers
CACHE_BYTES = 256 * 1024**2

_rendered: OrderedDict[bytes, np.ndarray] = OrderedDict()  # used by the one worker thread
_size = 0


def shift(
    audio: np.ndarray, rate: int, semis: np.ndarray, progress: Callable[[float], None]
) -> np.ndarray:
    """``audio`` (channels, frames) moved by ``semis`` (one value per frame of ``audio``,
    piecewise constant)."""
    n = audio.shape[1]
    out = np.array(audio, np.float32, copy=True)
    semis = np.round(_glide(np.asarray(semis, np.float64), rate) / GRID) * GRID
    changes = np.flatnonzero(np.diff(semis)) + 1
    starts, ends = np.concatenate([[0], changes]), np.concatenate([changes, [n]])
    pad = int(PAD_S * rate)
    # half a crossfade at each change, the same for the step before and the step after
    lengths = ends - starts
    halves = np.minimum(int(XFADE_S * rate) // 2, np.minimum(lengths[:-1], lengths[1:]) // 2)
    halves = np.concatenate([[0], halves, [0]])  # none at the very start and end
    steps = []  # (a1, b1): the step and its crossfades; (a0, b0): with context; shift; fades
    for k, (a, b) in enumerate(zip(starts.tolist(), ends.tolist(), strict=True)):
        if semis[a] != 0.0:
            fade_in, fade_out = int(halves[k]), int(halves[k + 1])
            a1, b1 = a - fade_in, b + fade_out
            steps.append((a1, b1, max(a1 - pad, 0), min(b1 + pad, n), semis[a], fade_in, fade_out))
    wets = _render_all(audio, rate, [(a0, b0, v) for _, _, a0, b0, v, _, _ in steps], progress)
    for (a1, b1, a0, _, _, fade_in, fade_out), piece in zip(steps, wets, strict=True):
        weight = np.ones(b1 - a1, np.float32)
        if fade_in:
            weight[: 2 * fade_in] = _ramp(2 * fade_in)
        if fade_out:
            weight[-2 * fade_out :] = np.minimum(weight[-2 * fade_out :], _ramp(2 * fade_out)[::-1])
        # crossfades sum to one, so each step replaces its share of the original
        out[:, a1:b1] += (piece[:, a1 - a0 : b1 - a0] - audio[:, a1:b1]) * weight
    return out


def _glide(semis: np.ndarray, rate: int) -> np.ndarray:
    """Each jump of the step curve becomes a staircase of jumps of at most GLIDE_STEP,
    spread over GLIDE_S around it (less when a neighbouring step is short)."""
    out = semis.copy()
    changes = np.flatnonzero(np.diff(semis)) + 1
    bounds = np.concatenate([[0], changes, [len(semis)]])
    for j, c in enumerate(changes):
        a, b = semis[c - 1], semis[c]
        parts = int(np.ceil(abs(b - a) / GLIDE_STEP)) - 1  # stairs between a and b
        half = min(int(GLIDE_S * rate) // 2, (c - bounds[j]) // 2, (bounds[j + 2] - c) // 2)
        if parts < 1 or half < parts:
            continue
        edges = c - half + np.round(np.arange(parts + 1) * 2 * half / parts).astype(np.int64)
        for i in range(parts):
            out[edges[i] : edges[i + 1]] = a + (b - a) * (i + 1) / (parts + 1)
    return out


def _ramp(length: int) -> np.ndarray:
    """0 -> 1, raised cosine (it and its mirror sum to one)."""
    return (0.5 - 0.5 * np.cos(np.pi * (np.arange(length) + 0.5) / length)).astype(np.float32)


def _render_all(
    audio: np.ndarray,
    rate: int,
    spans: list[tuple[int, int, float]],
    progress: Callable[[float], None],
) -> list[np.ndarray]:
    """Each span ``(start, end, shift)`` of ``audio`` moved by its shift: from the cache, or
    rendered with the other pieces of the same shift, BATCH_S at a time."""
    global _size
    keys = [
        hashlib.blake2b(audio[:, a:b].tobytes() + f"{v:.4f}/{rate}".encode()).digest()
        for a, b, v in spans
    ]
    out: list[np.ndarray | None] = [None] * len(spans)
    todo: dict[float, list[int]] = defaultdict(list)
    for i, key in enumerate(keys):
        if key in _rendered:
            _rendered.move_to_end(key)
            out[i] = _rendered[key]
        else:
            todo[round(spans[i][2], 4)].append(i)
    batches = []
    for value, indices in todo.items():
        batch, size = [], 0
        for i in indices:
            batch.append(i)
            size += spans[i][1] - spans[i][0]
            if size >= BATCH_S * rate:
                batches.append((value, batch))
                batch, size = [], 0
        if batch:
            batches.append((value, batch))
    for done, (value, batch) in enumerate(batches):
        pieces = [audio[:, spans[i][0] : spans[i][1]] for i in batch]
        joined = np.ascontiguousarray(np.concatenate(pieces, axis=1), np.float32)
        moved = np.zeros_like(joined)  # same length (a fixed shift keeps it; just in case)
        rendered = pedalboard.time_stretch(joined, rate, 1.0, value)[:, : joined.shape[1]]
        moved[:, : rendered.shape[1]] = rendered
        at = 0
        for i, piece in zip(batch, pieces, strict=True):
            out[i] = moved[:, at : at + piece.shape[1]]
            at += piece.shape[1]
            _rendered[keys[i]] = out[i]
            _size += out[i].nbytes
        while _size > CACHE_BYTES and len(_rendered) > 1:
            _size -= _rendered.popitem(last=False)[1].nbytes
        progress((done + 1) / len(batches))
    return out  # type: ignore[return-value]
