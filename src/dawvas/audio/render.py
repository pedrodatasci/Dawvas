"""Offline render (bounce/export) with the very same Mixer the callback uses.

Same block size, same order, a fresh limiter: what is written is what the app plays.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

from dawvas.audio.engine import DEFAULT_BLOCKSIZE
from dawvas.audio.mixer import CHANNELS, Mixer, MixSnapshot

FORMATS = {  # extension -> AudioFile writer options
    ".wav": {"bit_depth": 24},
    ".flac": {"bit_depth": 24},
    ".mp3": {"quality": 320},
}
WRITE_FRAMES = 48000  # blocks gathered per file write


class RenderCancelled(Exception):
    pass


def render(
    snapshot: MixSnapshot,
    start: int,
    end: int,
    rate: int,
    block: int = DEFAULT_BLOCKSIZE,
    progress: Callable[[float], None] | None = None,
) -> np.ndarray:
    """``[start, end)`` of the mix as one (2, frames) array."""
    out = np.zeros((CHANNELS, max(0, end - start)), np.float32)
    for pos, chunk in blocks(snapshot, start, end, rate, block, progress):
        out[:, pos - start : pos - start + chunk.shape[1]] = chunk
    return out


def blocks(snapshot, start, end, rate, block=DEFAULT_BLOCKSIZE, progress=None):
    """(position, block of the mix) from ``start`` to ``end``, one block at a time."""
    mixer = Mixer(block, rate)
    for pos in range(start, end, block):
        n = min(block, end - pos)
        yield pos, mixer.render(snapshot, pos, n)
        if progress is not None:
            progress((pos + n - start) / max(1, end - start))


def export(
    snapshot: MixSnapshot,
    path: Path,
    start: int,
    end: int,
    rate: int,
    progress: Callable[[float], None] | None = None,
) -> None:
    """Writes ``path`` (format from its extension). ``progress`` may raise RenderCancelled;
    the file is written under a temporary name and only appears when complete."""
    path = Path(path)
    options = FORMATS[path.suffix.lower()]
    tmp = path.with_name(f"{path.stem}.parcial{path.suffix}")
    pending: list[np.ndarray] = []
    try:
        with AudioFile(str(tmp), "w", rate, CHANNELS, **options) as f:
            buffered = 0
            for _, chunk in blocks(snapshot, start, end, rate, DEFAULT_BLOCKSIZE, progress):
                pending.append(chunk.copy())
                buffered += chunk.shape[1]
                if buffered >= WRITE_FRAMES:
                    f.write(np.concatenate(pending, axis=1))
                    pending, buffered = [], 0
            if pending:
                f.write(np.concatenate(pending, axis=1))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
