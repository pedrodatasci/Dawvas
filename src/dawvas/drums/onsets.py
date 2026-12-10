"""Attacks, tempo and beats of a take (the classic onset-strength / dynamic-programming beat
tracker, as in librosa, in plain numpy so it needs nothing beyond the base install).

Frames are ``hop = rate // FPS`` samples apart, centred on ``frame * hop``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

FPS = 100  # analysis frames per second
N_FFT = 2048
BANDS = 64  # log-spaced bands for the onset strength (like a mel spectrogram)
F_LO, F_HI = 30.0, 11_000.0
CHROMA_LO, CHROMA_HI = 60.0, 5000.0
TOP_DB = 80.0
BLOCK = 2048  # frames per FFT block (bounded memory on long takes)

PRIOR_BPM, PRIOR_OCTAVES = 120.0, 1.0  # where tempi usually are, and how wide
BPM_RANGE = (40.0, 240.0)
TIGHTNESS = 100.0  # how much the beat tracker resists tempo changes (drift still passes)


@dataclass(slots=True)
class Features:
    hop: int
    strength: np.ndarray  # (frames,) onset strength
    chroma: np.ndarray  # (12, frames) pitch-class energy
    level_db: np.ndarray  # (frames,) loudness, dBFS


def features(mono: np.ndarray, rate: int, progress: Callable[[float], None]) -> Features:
    """Onset strength (median over log bands of the rising log power), chroma and level."""
    hop = rate // FPS
    frames = len(mono) // hop + 1
    pad = np.pad(mono.astype(np.float32), (N_FFT // 2, N_FFT // 2 + hop))
    window = np.hanning(N_FFT + 1)[:-1].astype(np.float32)
    freqs = np.fft.rfftfreq(N_FFT, 1 / rate)
    edges = np.geomspace(F_LO, min(F_HI, rate / 2), BANDS + 1)
    band_of = np.searchsorted(edges, freqs) - 1
    in_bands = (band_of >= 0) & (band_of < BANDS)
    to_bands = np.zeros((len(freqs), BANDS), np.float32)
    to_bands[np.flatnonzero(in_bands), band_of[in_bands]] = 1.0
    with np.errstate(divide="ignore"):
        pitch = np.rint(69 + 12 * np.log2(freqs / 440.0))
    tonal = (freqs >= CHROMA_LO) & (freqs <= CHROMA_HI)
    to_chroma = np.zeros((len(freqs), 12), np.float32)
    to_chroma[np.flatnonzero(tonal), pitch[tonal].astype(int) % 12] = 1.0
    bands = np.empty((frames, BANDS), np.float32)
    chroma = np.empty((frames, 12), np.float32)
    level = np.empty(frames, np.float32)
    windows = np.lib.stride_tricks.sliding_window_view(pad, N_FFT)[::hop][:frames]
    for a in range(0, frames, BLOCK):
        b = min(frames, a + BLOCK)
        chunk = windows[a:b]
        power = np.abs(np.fft.rfft(chunk * window, axis=1)) ** 2
        bands[a:b] = power @ to_bands
        chroma[a:b] = power @ to_chroma
        level[a:b] = np.mean(chunk**2, axis=1)
        progress(b / frames)
    db = 10 * np.log10(np.maximum(bands, 1e-10))
    db = np.maximum(db, db.max() - TOP_DB)
    rise = np.maximum(0.0, np.diff(db, axis=0))
    strength = np.concatenate([[0.0], np.median(rise, axis=1)]).astype(np.float32)
    level_db = 10 * np.log10(np.maximum(level, 1e-12))  # mean square over the frame
    return Features(hop, strength, chroma.T.copy(), level_db.astype(np.float32))


def tempo(strength: np.ndarray, fps: float = FPS) -> float:
    """BPM: the autocorrelation peak of the onset strength, weighed by a log-normal prior
    (the half/double-tempo peaks are there too; the prior prefers the usual range)."""
    x = strength - strength.mean()
    n = len(x)
    spectrum = np.fft.rfft(x, 2 * n)
    ac = np.fft.irfft(np.abs(spectrum) ** 2)[:n]
    lags = np.arange(n, dtype=float)
    lo = max(1, int(fps * 60 / BPM_RANGE[1]))
    hi = min(n - 2, int(fps * 60 / BPM_RANGE[0]))
    bpm = fps * 60 / lags[lo : hi + 1]
    prior = np.exp(-0.5 * (np.log2(bpm / PRIOR_BPM) / PRIOR_OCTAVES) ** 2)
    scored = np.maximum(ac[lo : hi + 1], 0) * prior
    i = int(np.argmax(scored)) + lo
    if lo < i < hi:  # parabolic peak: a fraction of a frame matters at 100 fps
        a, b, c = ac[i - 1], ac[i], ac[i + 1]
        denom = a - 2 * b + c
        lag = i + (0.5 * (a - c) / denom if denom < 0 else 0.0)
    else:
        lag = float(i)
    return float(fps * 60 / lag)


def track(strength: np.ndarray, bpm: float, fps: float = FPS) -> np.ndarray:
    """Beat frames: the path through the onsets that best fits the tempo, each step paying
    ``TIGHTNESS * log(step / period)^2`` (so a drifting tempo is followed, a jump is not)."""
    period = fps * 60 / bpm
    std = strength.std()
    norm = strength / std if std > 0 else strength
    k = np.arange(-int(period), int(period) + 1)
    local = np.convolve(norm, np.exp(-0.5 * (k * 32 / period) ** 2), "same")
    n = len(local)
    steps = np.arange(round(period / 2), int(2 * period) + 1)
    cost = -TIGHTNESS * np.log(steps / period) ** 2
    score = np.empty(n)
    back = np.full(n, -1)
    started = False
    floor = 0.01 * local.max()
    for i in range(n):
        j = i - steps
        ok = j >= 0
        if started and ok.any():
            cand = score[j[ok]] + cost[ok]
            best = int(np.argmax(cand))
            score[i] = local[i] + cand[best]
            back[i] = j[ok][best]
        else:
            score[i] = local[i]
            started = started or local[i] >= floor
    peaks = np.flatnonzero((score[1:-1] > score[:-2]) & (score[1:-1] >= score[2:])) + 1
    if not peaks.size:
        return np.zeros(0, int)
    good = peaks[score[peaks] >= 0.5 * np.median(score[peaks])]
    beats = [int(good[-1])]
    while back[beats[-1]] >= 0:
        beats.append(int(back[beats[-1]]))
    return np.array(beats[::-1])
