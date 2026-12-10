"""Waveform overview: min/max mipmaps at 256, 1024 and 4096 frames per point.

Built once in the background after decoding and cached next to the source ``.npy`` as
``<key>.peaks.npz``. Channels are merged (min of mins, max of maxes).
"""

from __future__ import annotations

import math
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np

LEVELS = (256, 1024, 4096)
CHUNK = LEVELS[0] * 4096  # frames per pass while building, keeps memory flat


@dataclass(frozen=True, slots=True, eq=False)
class Peaks:
    levels: dict[int, np.ndarray]  # frames per point -> (2, points): row 0 min, row 1 max


def build_peaks(data: np.ndarray) -> Peaks:
    frames = data.shape[1]
    step = LEVELS[0]
    base = np.zeros((2, -(-frames // step)), np.float32)
    for c0 in range(0, frames, CHUNK):
        block = np.asarray(data[:, c0 : c0 + CHUNK])
        idx = np.arange(0, block.shape[1], step)
        out = slice(c0 // step, c0 // step + len(idx))
        base[0, out] = np.minimum.reduceat(block.min(axis=0), idx)
        base[1, out] = np.maximum.reduceat(block.max(axis=0), idx)
    levels = {step: base}
    for coarse, fine in zip(LEVELS[1:], LEVELS, strict=False):
        prev = levels[fine]
        idx = np.arange(0, prev.shape[1], coarse // fine)
        levels[coarse] = (
            np.stack([np.minimum.reduceat(prev[0], idx), np.maximum.reduceat(prev[1], idx)])
            if prev.shape[1]
            else np.zeros((2, 0), np.float32)
        )
    return Peaks(levels)


def load_or_build_peaks(data: np.ndarray, cache_file: Path) -> Peaks:
    if cache_file.exists():
        try:
            with np.load(cache_file) as npz:
                return Peaks({int(k): npz[k] for k in npz.files})
        except OSError:  # Windows, while another job's replace lands on it: build our own
            pass
    peaks = build_peaks(data)
    # two sources with the same content build the same file at once: each writes its own
    # temporary file, and the one that loses the race keeps the winner's
    tmp = cache_file.with_name(f"{cache_file.name}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("wb") as f:
            np.savez(f, **{str(k): v for k, v in peaks.levels.items()})
        if not cache_file.exists():
            os.replace(tmp, cache_file)
    except OSError:
        if not cache_file.exists():
            raise
    finally:
        tmp.unlink(missing_ok=True)
    return peaks


def column_minmax(
    data: np.ndarray, peaks: Peaks, start: float, fpp: float, columns: int
) -> tuple[np.ndarray, np.ndarray]:
    """Min/max of each screen column; column ``k`` covers source frames
    ``[start + k*fpp, start + (k+1)*fpp)``. Uses the coarsest level that is still finer
    than one column, or the raw samples when zoomed in further than 256 frames/px."""
    frames = data.shape[1]
    unit = max((lv for lv in LEVELS if lv <= fpp), default=1)
    first = int(max(start, 0) // unit)
    last = min(math.ceil((start + columns * fpp) / unit), -(-frames // unit))
    if columns <= 0 or last <= first:
        empty = np.zeros(max(columns, 0), np.float32)
        return empty, empty
    if unit == 1:
        seg = np.asarray(data[:, first:last])
        lo, hi = seg.min(axis=0), seg.max(axis=0)
    else:
        level = peaks.levels[unit]
        lo, hi = level[0, first:last], level[1, first:last]
    edges = ((start + np.arange(columns) * fpp) // unit).astype(np.int64) - first
    np.clip(edges, 0, len(lo) - 1, out=edges)
    return np.minimum.reduceat(lo, edges), np.maximum.reduceat(hi, edges)
