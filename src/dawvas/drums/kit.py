"""A simple rock beat on the grid, with synthesized pieces (no samples, no license): kick on
1 and 3, snare on 2 and 4, hi-hat on eighths, a crash where the guitar starts (or comes
back). Each piece is its own mono track, at a level that sits under the guitar.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt

from dawvas.drums.grid import BEATS_PER_BAR, Grid, is_playing, variant

SEED = 1  # the noise in snare, hat and crash: the same drums every time
UNDER = 0.65  # hits relative to the guitar's peak: guitar + drums stay near 0 dBFS
KICK, SNARE, HAT_ON, HAT_UP, HAT_OFF, CRASH = 0.9, 0.55, 0.22, 0.18, 0.12, 0.25
CEILING = 0.99
LONG_GAP = 1.5  # no hat between two beats further apart than this many usual beats
KIT_ORDER = ("kick", "snare", "hat", "crash")  # = PIECES order


def sounds(rate: int) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(SEED)

    def t(seconds: float) -> np.ndarray:
        return np.arange(int(seconds * rate)) / rate

    def noise(n: int, sos: np.ndarray) -> np.ndarray:
        x = sosfilt(sos, rng.standard_normal(n))
        return x / np.abs(x).max()

    tk = t(0.45)
    kick = np.sin(2 * np.pi * np.cumsum(50 + 110 * np.exp(-tk / 0.03)) / rate)
    kick *= np.exp(-tk / 0.16)
    ramp = min(len(kick), rate // 1000)
    kick[:ramp] *= np.linspace(0, 1, ramp)
    ts = t(0.25)
    band = butter(2, [1500, min(9000, 0.45 * rate)], "bandpass", fs=rate, output="sos")
    snare = 0.6 * noise(len(ts), band) * np.exp(-ts / 0.07)
    snare += 0.5 * np.sin(2 * np.pi * 190 * ts) * np.exp(-ts / 0.05)
    th = t(0.08)
    hat = noise(len(th), butter(4, 7000, "highpass", fs=rate, output="sos")) * np.exp(-th / 0.018)
    tc = t(1.5)
    crash = noise(len(tc), butter(2, 4000, "highpass", fs=rate, output="sos"))
    crash *= np.exp(-tc / 0.5)
    out = {}
    for name, x in zip(KIT_ORDER, (kick, snare, hat, crash), strict=True):
        n = len(x) // 4  # the last quarter fades to 0: no step where the sound ends
        x[-n:] *= 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, n))
        out[name] = x.astype(np.float32)
    return out


def render(grid: Grid, tempo_step: int, shift: int, length: int, rate: int) -> list[np.ndarray]:
    """One (1, length) float32 track per piece, in ``PIECES`` order."""
    beats, downbeat = variant(grid, tempo_step, shift)
    kit = sounds(rate)
    out = {name: np.zeros(length, np.float32) for name in KIT_ORDER}
    scale = UNDER * grid.peak

    def hit(name: str, seconds: float, gain: float) -> None:
        i = round(seconds * rate)
        if 0 <= i < length:
            sound = kit[name]
            j = min(length, i + len(sound))
            out[name][i:j] += gain * scale * sound[: j - i]

    playing = is_playing(grid, beats)
    crash_due = True  # on the first "1" each time the guitar starts
    for k, (at, on) in enumerate(zip(beats, playing, strict=True)):
        if not on:
            crash_due = True
            continue
        pos = (k - downbeat) % BEATS_PER_BAR
        if pos == 0 and crash_due:
            hit("crash", at, CRASH)
            crash_due = False
        down = pos % 2 == 0
        hit("kick" if down else "snare", at, KICK if down else SNARE)
        hit("hat", at, HAT_ON if down else HAT_UP)
    if len(beats) > 1:
        gaps = np.diff(beats)
        ups = (beats[:-1] + beats[1:]) / 2
        usual = np.median(gaps)
        for at, gap, a, b in zip(ups, gaps, playing[:-1], playing[1:], strict=True):
            if a and b and gap < LONG_GAP * usual:
                hit("hat", at, HAT_OFF)
    tracks = [np.clip(out[name], -CEILING, CEILING)[None, :] for name in KIT_ORDER]
    return tracks
