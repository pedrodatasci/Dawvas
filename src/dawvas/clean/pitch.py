"""The pitch of a monophonic voice over time: YIN (de Cheveigné & Kawahara, 2002), vectorized.

The voice is analysed at 16 kHz (its fundamental is under 1 kHz) in frames every 5 ms. For each
frame, the cumulative mean normalized difference d'(lag) says how unlike itself the signal is
one lag later; the pitch period is the first dip under THRESHOLD (refined to its bottom and
between samples), and the dip's depth says whether the frame is voiced at all.
"""

from __future__ import annotations

from math import gcd

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import ndimage
from scipy.signal import resample_poly

RATE = 16000
HOP = 80  # 5 ms between frames
WINDOW = 400  # 25 ms compared with itself
F_MIN, F_MAX = 70.0, 1000.0
LAG_MIN, LAG_MAX = int(RATE / F_MAX), int(np.ceil(RATE / F_MIN)) + 1
THRESHOLD = 0.15  # the first dip under this is the period
APERIODIC = 0.3  # a frame whose dip stays above this is noise, a breath or a consonant
GATE_DB = 45.0  # frames this far under the loudest ones are silence
OCTAVE_JUMP = 7.0  # semitones off the local median: an octave error, replaced by the median
MIN_VOICED = 6  # frames (30 ms): shorter voiced blips are left alone
MAX_HOLE = 3  # frames (15 ms): shorter unvoiced holes inside a note are filled
CHUNK = 2048  # frames per FFT pass (memory)
N_FFT = 1024  # >= WINDOW + LAG_MAX + WINDOW


def frame_times(count: int) -> np.ndarray:
    """Seconds at the middle of each frame's window."""
    return (np.arange(count) * HOP + WINDOW / 2) / RATE


def track(mono: np.ndarray, rate: int) -> np.ndarray:
    """``mono`` (frames,) at ``rate`` -> f0 in Hz for every 5 ms frame, 0 where unvoiced."""
    g = gcd(RATE, rate)
    x = resample_poly(np.asarray(mono, np.float64), RATE // g, rate // g)
    count = max(len(x) // HOP, 1)
    length = WINDOW + LAG_MAX + 1
    padded = np.concatenate([x, np.zeros(count * HOP + length - len(x))])
    frames = sliding_window_view(padded, length)[: count * HOP : HOP]
    lag = np.zeros(count)
    aperiodic = np.ones(count)
    energy = np.zeros(count)
    for a in range(0, count, CHUNK):
        lag[a : a + CHUNK], aperiodic[a : a + CHUNK], energy[a : a + CHUNK] = _yin(
            frames[a : a + CHUNK]
        )
    loud = energy > np.percentile(energy, 99) * 10 ** (-GATE_DB / 10)
    voiced = (aperiodic < APERIODIC) & loud & (lag > 0)
    semis = np.where(voiced, 12 * np.log2(RATE / np.maximum(lag, 1e-9) / 440.0), np.nan)
    return _clean(semis, voiced)


def _yin(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(lag in samples, its d' value, the window's energy) for each frame."""
    head = frames[:, :WINDOW]
    r = np.fft.irfft(np.conj(np.fft.rfft(head, N_FFT)) * np.fft.rfft(frames, N_FFT), N_FFT)[
        :, : LAG_MAX + 1
    ]
    squares = np.concatenate([np.zeros((len(frames), 1)), np.cumsum(frames**2, axis=1)], axis=1)
    lags = np.arange(LAG_MAX + 1)
    e0 = squares[:, WINDOW]
    shifted = squares[:, lags + WINDOW] - squares[:, lags]
    d = np.maximum(e0[:, None] + shifted - 2 * r, 0.0)
    d[:, 0] = 0.0
    total = np.cumsum(d[:, 1:], axis=1)
    cmnd = np.ones_like(d)
    cmnd[:, 1:] = d[:, 1:] * lags[1:] / np.maximum(total, 1e-12)

    rows = np.arange(len(frames))
    search = cmnd[:, LAG_MIN:LAG_MAX]
    below = search < THRESHOLD
    first = np.where(below.any(axis=1), below.argmax(axis=1), search.argmin(axis=1)) + LAG_MIN
    for _ in range(LAG_MAX):  # walk down to the bottom of the dip
        down = (first < LAG_MAX - 1) & (
            cmnd[rows, np.minimum(first + 1, LAG_MAX)] < cmnd[rows, first]
        )
        if not down.any():
            break
        first += down
    a, b, c = (cmnd[rows, np.clip(first + k, 0, LAG_MAX)] for k in (-1, 0, 1))
    bend = a - 2 * b + c
    fine = np.where(np.abs(bend) > 1e-12, 0.5 * (a - c) / np.where(bend == 0, 1, bend), 0.0)
    return first + np.clip(fine, -1, 1), b, e0 / WINDOW


def _clean(semis: np.ndarray, voiced: np.ndarray) -> np.ndarray:
    """Fixes octave errors, fills tiny holes, drops tiny blips; back to Hz (0 = unvoiced)."""
    if not voiced.any():
        return np.zeros(len(semis))
    index = np.arange(len(semis))
    filled = np.interp(index, index[voiced], semis[voiced])
    median = ndimage.median_filter(filled, size=9, mode="nearest")
    filled = np.where(np.abs(filled - median) > OCTAVE_JUMP, median, filled)
    voiced = ndimage.binary_closing(voiced, np.ones(MAX_HOLE + 2, bool))
    voiced = ndimage.binary_opening(voiced, np.ones(MIN_VOICED, bool))
    return np.where(voiced, 440.0 * 2 ** (filled / 12), 0.0)
