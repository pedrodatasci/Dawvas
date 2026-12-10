"""A noise floor that follows the recording over time (minimum statistics).

One profile for a whole file is not enough: phones raise their gain in quiet passages, a fan
turns on, the room changes. Per frequency bin, the noise here is the lowest smoothed level
within a few seconds around each moment: singing and speech leave gaps, noise does not.

A note held longer than that window would look like noise, so moments with a clear pitch are
left out: across them the estimate carries over from the nearest moments without one.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from dawvas.clean.stft import HOP

DECIMATE = 8  # STFT frames per coarse step (~85 ms at 48 kHz)
WINDOW_S = 3.0  # the floor is the minimum within this window
SKIP_MARGIN = 2  # coarse steps (~170 ms) skipped around what ``skip`` marks
BIAS = 2.4  # the minimum of averaged noise sits this far under its mean (white/pink noise)


def coarse(power: np.ndarray) -> np.ndarray:
    """Mean power over groups of DECIMATE frames: (frames, bins) -> (groups, bins)."""
    starts = np.arange(0, len(power), DECIMATE)
    counts = np.diff(np.append(starts, len(power)))
    return np.add.reduceat(power, starts, axis=0) / counts[:, None]


def track(
    coarse_power: np.ndarray,
    rate: int,
    lowest: np.ndarray,
    skip: np.ndarray,
    window_s: float = WINDOW_S,
) -> np.ndarray:
    """Noise power per coarse step and bin, never under ``lowest`` (a per-bin floor).

    ``skip`` marks the steps that must not be taken for noise (a sung moment). Where every
    step in the window was skipped, the nearest estimate in time carries over."""
    step = max(1, round(window_s * rate / (DECIMATE * HOP)))
    p = ndimage.uniform_filter1d(coarse_power, 3, axis=1, mode="nearest")
    # the steps right next to a skipped one hold a bit of it (onsets, tails): skip them too
    p[ndimage.binary_dilation(skip, np.ones(2 * SKIP_MARGIN + 1, bool))] = np.inf
    p = ndimage.minimum_filter1d(p, step, axis=0, mode="nearest")
    p = _nearest_known(p)
    p = ndimage.uniform_filter1d(p, max(1, step // 2), axis=0, mode="nearest")  # glide
    return np.maximum(p * BIAS, lowest).astype(np.float32)


def _nearest_known(p: np.ndarray) -> np.ndarray:
    """Replaces each inf by the nearest finite value of its bin in time (0 if none)."""
    known = np.isfinite(p)
    if known.all():
        return p
    n = len(p)
    rows = np.arange(n)[:, None]
    before = np.maximum.accumulate(np.where(known, rows, -1), axis=0)
    after = np.minimum.accumulate(np.where(known, rows, n)[::-1], axis=0)[::-1]
    use_before = (before >= 0) & ((after >= n) | (rows - before <= after - rows))
    index = np.clip(np.where(use_before, before, after), 0, n - 1)
    out = np.take_along_axis(p, index, axis=0)
    out[~np.isfinite(out)] = 0.0  # never known: ``lowest`` takes over
    return out


def at_frames(noise: np.ndarray, start: int, stop: int) -> np.ndarray:
    """The track at STFT frames ``[start, stop)``, interpolated between coarse steps."""
    pos = (np.arange(start, stop) + 0.5) / DECIMATE - 0.5
    g0 = np.clip(np.floor(pos).astype(np.int64), 0, len(noise) - 1)
    g1 = np.minimum(g0 + 1, len(noise) - 1)
    w = np.clip(pos - g0, 0.0, 1.0)[:, None].astype(np.float32)
    return noise[g0] * (1.0 - w) + noise[g1] * w
