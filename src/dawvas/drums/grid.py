"""The beat grid of a guitar take: where each beat falls (it drifts: no click), which beat is
the "1" of the bar, and where the guitar is playing at all. Corrections (half/double tempo,
move the "1") are made from the grid found, without analysing again.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import butter, sosfilt

from dawvas.drums.onsets import FPS, features, tempo, track

BEATS_PER_BAR = 4
SNAP_S = 0.06  # a beat moves to the onset peak at most this far
ATTACK_HZ = 2000.0  # where a strum's start is sharpest
ATTACK_RISE = 0.3  # the attack starts where the level is this far from the floor to the peak
CHORD_S = 0.25  # the chord at a beat: the chroma over this long after it
QUIET_DB = 35.0  # below the take's loud level by this much: not playing
FLOOR_DB = -60.0  # ...or below this, whatever the take's level
GAP_S = 1.0  # quiet shorter than this is still playing (rests between strums)
SMOOTH_S = 0.2


@dataclass(slots=True)
class Grid:
    beats: list[float]  # seconds from the clip's start
    downbeat: int  # index of the first "1" among the first BEATS_PER_BAR beats
    playing: list[tuple[float, float]]  # (start, end) seconds where the guitar plays
    peak: float  # the take's peak level (the drums are made to sit under it)
    bpm: float  # the tempo found (average)

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self)))

    @classmethod
    def load(cls, path: Path) -> Grid:
        data = json.loads(path.read_text())
        data["playing"] = [tuple(span) for span in data["playing"]]
        return cls(**data)


def analyse(audio: np.ndarray, rate: int, progress: Callable[[float], None]) -> Grid:
    mono = np.asarray(audio, np.float32).mean(0) if audio.ndim == 2 else np.asarray(audio)
    feats = features(mono, rate, lambda v: progress(0.8 * v))
    bpm = tempo(feats.strength)
    frames = track(feats.strength, bpm)
    progress(0.9)
    frames = _snap(frames, feats.strength)
    beats = frames * feats.hop / rate + _attack_offsets(mono, rate, frames * feats.hop)
    downbeat = _downbeat(frames, feats.chroma)
    progress(1.0)
    return Grid(
        beats=[round(float(b), 5) for b in beats],
        downbeat=downbeat,
        playing=_playing(feats.level_db),
        peak=float(np.abs(mono).max()) if mono.size else 0.0,
        bpm=round(bpm, 2),
    )


def variant(grid: Grid, tempo_step: int, shift: int) -> tuple[np.ndarray, int]:
    """Beats and the "1" for half (-1), found (0) or double (+1) tempo, the "1" moved by
    ``shift`` beats."""
    beats = np.asarray(grid.beats, float)
    d = grid.downbeat
    if tempo_step < 0 and len(beats) > 1:  # every other beat, keeping the bars' "1"s
        keep = np.arange(d % 2, len(beats), 2)
        bar = next((j for j, k in enumerate(keep) if (k - d) % (2 * BEATS_PER_BAR) == 0), 0)
        beats, d = beats[keep], bar
    elif tempo_step > 0 and len(beats) > 1:  # a beat between every two
        double = np.empty(2 * len(beats) - 1)
        double[0::2], double[1::2] = beats, (beats[:-1] + beats[1:]) / 2
        beats, d = double, 2 * d
    return beats, (d + shift) % BEATS_PER_BAR


def is_playing(grid: Grid, seconds: np.ndarray) -> np.ndarray:
    seconds = np.asarray(seconds, float)
    inside = np.zeros(seconds.shape, bool)
    for a, b in grid.playing:
        inside |= (seconds >= a) & (seconds < b)
    return inside


def _snap(frames: np.ndarray, strength: np.ndarray) -> np.ndarray:
    """Each beat onto its onset peak (offsets smoothed: one odd strum doesn't drag a beat)."""
    if not frames.size:
        return frames
    w = int(SNAP_S * FPS)
    offsets = []
    for f in frames:
        lo = max(0, f - w)
        offsets.append(lo + int(np.argmax(strength[lo : f + w + 1])) - f)
    smooth = median_filter(np.asarray(offsets, float), size=5, mode="nearest")
    return np.clip(frames + np.rint(smooth).astype(int), 0, len(strength) - 1)


def _attack_offsets(mono: np.ndarray, rate: int, samples: np.ndarray) -> np.ndarray:
    """Seconds from each beat to where its strum starts: the onset peak comes ~20 ms after
    the attack begins, and drums put there sound late."""
    if not samples.size:
        return np.zeros(0)
    high = sosfilt(butter(2, ATTACK_HZ, "highpass", fs=rate, output="sos"), mono)
    ms = max(1, rate // 1000)
    power = np.concatenate([[0.0], np.cumsum(high.astype(np.float64) ** 2)])
    env = np.sqrt(np.maximum(0.0, power[ms:] - power[:-ms]) / ms)
    reach = int(2 * SNAP_S * rate)
    offsets = []
    for s in samples:
        lo = max(0, s - reach)
        seg = env[lo : s + reach]
        if not seg.size:
            offsets.append(0.0)
            continue
        peak = int(np.argmax(seg))
        floor = np.median(seg)
        under = np.flatnonzero(seg[:peak] < floor + ATTACK_RISE * (seg[peak] - floor))
        start = under[-1] if under.size else peak
        offsets.append((lo + start - s) / rate)
    return median_filter(np.asarray(offsets), size=5, mode="nearest")


def _downbeat(frames: np.ndarray, chroma: np.ndarray) -> int:
    """The "1": the beat (of each BEATS_PER_BAR) where the chord changes most often."""
    if len(frames) < 2 * BEATS_PER_BAR:
        return 0
    span = int(CHORD_S * FPS)
    chords = np.stack([chroma[:, f : f + span].mean(1) for f in frames])
    chords /= np.linalg.norm(chords, axis=1, keepdims=True) + 1e-12
    change = np.concatenate([[0.0], 1 - np.sum(chords[1:] * chords[:-1], axis=1)])
    return int(np.argmax([change[k::BEATS_PER_BAR].mean() for k in range(BEATS_PER_BAR)]))


def _playing(level_db: np.ndarray) -> list[tuple[float, float]]:
    """Where the guitar plays: the level (smoothed) above the take's loud level less
    QUIET_DB, short rests bridged."""
    if not level_db.size:
        return []
    w = max(1, int(SMOOTH_S * FPS))
    smooth = 10 * np.log10(np.convolve(10 ** (level_db / 10), np.ones(w) / w, "same") + 1e-12)
    loud = np.percentile(smooth, 95)
    on = smooth > max(loud - QUIET_DB, FLOOR_DB)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(np.int8), [0]])))
    spans: list[tuple[float, float]] = []
    for a, b in zip(edges[0::2], edges[1::2], strict=True):
        if spans and a / FPS - spans[-1][1] < GAP_S:
            spans[-1] = (spans[-1][0], b / FPS)
        else:
            spans.append((a / FPS, b / FPS))
    return [(round(float(a), 3), round(float(b), 3)) for a, b in spans]
