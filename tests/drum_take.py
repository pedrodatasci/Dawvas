"""A synthetic rhythm guitar played without a click, with known beats, for the BATERIA tests.

Strummed eighths (down on the beat, louder; up between), the tempo drifting from 116 to
128 BPM, a chord change on every "1" (Em, C, G, D...). It starts with two pickup beats (so
the first "1" is the third beat) and rests for two whole bars in the middle.
"""

import numpy as np

RATE = 48000
START = 0.5
BPM_FROM, BPM_TO = 116.0, 128.0
PICKUP = 2  # beats before the first "1"
BARS = 14
REST_BAR, REST_BARS = 8, 2  # silent bars (counted from the first "1")
CHORDS = (
    (82.41, 123.47, 164.81, 196.0, 246.94, 329.63),  # Em
    (130.81, 164.81, 196.0, 261.63, 329.63),  # C
    (98.0, 123.47, 146.83, 196.0, 246.94, 392.0),  # G
    (146.83, 220.0, 293.66, 369.99),  # D
)


def beat_times() -> np.ndarray:
    n = PICKUP + 4 * BARS
    bpm = np.linspace(BPM_FROM, BPM_TO, n)
    return START + np.concatenate([[0.0], np.cumsum(60.0 / bpm[:-1])])


def _strum(out: np.ndarray, at: float, notes, gain: float, up: bool, rng) -> None:
    order = notes[::-1] if up else notes
    for i, f in enumerate(order):
        a = int((at + 0.005 * i) * RATE)
        t = np.arange(int(0.6 * RATE)) / RATE
        tone = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, 7))
        b = min(out.size, a + t.size)
        out[a:b] += gain * (tone * np.exp(-t / 0.22))[: b - a] / len(notes)
    a = int(at * RATE)
    out[a : a + 200] += gain * 0.5 * rng.standard_normal(200) * np.hanning(200)


def drum_take(seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    beats = beat_times()
    out = np.zeros(int((beats[-1] + 2.0) * RATE))
    rest = set(range(PICKUP + 4 * REST_BAR, PICKUP + 4 * (REST_BAR + REST_BARS)))
    for k, at in enumerate(beats):
        if k in rest:
            continue
        bar = (k - PICKUP) // 4
        notes = CHORDS[bar % len(CHORDS)]
        _strum(out, at, notes, 1.0, False, rng)
        if k + 1 < len(beats) and k + 1 not in rest:
            _strum(out, (at + beats[k + 1]) / 2, notes, 0.55, True, rng)
    out += 10 ** (-60 / 20) * rng.standard_normal(out.size)  # room
    out *= 0.5 / np.abs(out).max()
    return {
        "audio": out[None, :].astype(np.float32),
        "beats": beats,
        "downbeat": PICKUP,
        "rest": (beats[min(rest)], beats[max(rest) + 1]),
        "bpm": float(np.mean([BPM_FROM, BPM_TO])),
    }
