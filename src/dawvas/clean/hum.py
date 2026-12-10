"""Mains hum (50 or 60 Hz and its harmonics): found in the spectrum of what is there *all the
time* (a low percentile over 2 s segments: a guitar's partials come and go, hum stays), then
taken out by subtracting each line as a sinusoid, so the notes next to it are untouched.

Each harmonic is brought down to 0 Hz and low-passed (a 0.5 s Hann: partials more than a few
Hz away are gone), and the running median of that slow amplitude over 1.5 s is the hum:
whatever sits exactly on the line for that long is hum, while a pick's click or a partial
beating next to the line comes and goes and does not move a median. (A narrow band-pass alone
would ring: a strum would leave a hum-like tone before and after it.)
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import signal

MAINS = (50.0, 60.0)
MAX_HARMONICS = 24
PROMINENCE_DB = 6.0  # a harmonic counts if its line stands this far over its neighbourhood
ANALYSIS_S = 60  # the first minute is enough to find it
STEADY_PERCENTILE = 25  # per frequency, over 2 s segments: what is there all the time
BLOCKS_PER_S = 400  # first averaging of the line brought down to 0 Hz
SMOOTH_S = 0.5  # Hann low-pass of that (first zero 4 Hz away from the line)
DECIMATE = 4  # the slow amplitude then runs at 100 per second
MEDIAN_S = 1.5  # the hum is the median of the line over this long...
MEDIAN_HOP = 10  # ...taken every 10 values (0.1 s)


def find_hum(mono: np.ndarray, rate: int) -> tuple[float, list[int]] | None:
    """(fundamental in Hz, harmonic numbers) of the mains hum, or None if there is none."""
    seg = np.asarray(mono[: ANALYSIS_S * rate], np.float64)
    if seg.size < 2 * rate:
        return None
    nperseg = 2 * rate  # 0.5 Hz resolution
    freqs, _, spec = signal.spectrogram(seg, rate, nperseg=nperseg, noverlap=nperseg // 2)
    power = np.percentile(spec, STEADY_PERCENTILE, axis=1)
    df = freqs[1]

    def prominence(hz: float) -> tuple[float, float]:
        """(dB over the quieter part of the neighbourhood, exact peak frequency) near ``hz``."""
        near = np.flatnonzero(np.abs(freqs - hz) <= 1.0)
        around = np.flatnonzero((np.abs(freqs - hz) > 2.0) & (np.abs(freqs - hz) <= 12.0))
        if not near.size or not around.size:
            return 0.0, hz
        peak = near[np.argmax(power[near])]
        if power[peak] < power[np.abs(freqs - hz) <= 3.0].max():
            return 0.0, hz  # the skirt of something louder next to it, not a line of its own
        base = np.percentile(power[around], 25)  # a note next to the line must not hide it
        if 0 < peak < len(power) - 1:  # parabolic interpolation of the peak
            a, b, c = np.log(power[peak - 1 : peak + 2] + 1e-30)
            shift = 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0.0
        else:
            shift = 0.0
        return 10 * np.log10(power[peak] / max(base, 1e-30)), freqs[peak] + shift * df

    best = None
    for mains in MAINS:
        found = [(k, *prominence(k * mains)) for k in range(1, MAX_HARMONICS + 1)]
        strong = []
        for k, db, hz in found:  # hum comes in a dense series: a lone line far up is a note
            if db >= PROMINENCE_DB and (k <= 4 or any(j >= k - 2 for j, _, _ in strong)):
                strong.append((k, db, hz))
        score = sum(db for _, db, _ in strong)
        if strong and (best is None or score > best[0]):
            ks = np.array([k for k, _, _ in strong], float)
            hzs = np.array([hz for _, _, hz in strong])
            fundamental = float((ks * hzs).sum() / (ks**2).sum())  # least squares over the lines
            best = (score, fundamental, [k for k, _, _ in strong])
    if best is None or sum(k <= 4 for k in best[2]) < 2:  # a lone line is more likely a note
        return None
    return best[1], best[2]


def remove_hum(
    audio: np.ndarray, rate: int, fundamental: float, harmonics: list[int], amount: float
) -> np.ndarray:
    """``audio`` minus ``amount`` (0..1) of the hum lines, per channel.

    Within one block a line's slow amplitude is taken as constant, so going down to 0 Hz and
    back up are matrix products with one small table (lines x block samples): fast."""
    audio = np.asarray(audio, np.float32)
    ks = np.array([k for k in harmonics if k * fundamental < 0.45 * rate])
    if not ks.size or not audio.size:
        return audio.copy()
    channels, frames = audio.shape
    block = rate // BLOCKS_PER_S
    blocks = -(-frames // block)
    w = 2.0 * np.pi * fundamental / rate
    inside = w * np.outer(ks, np.arange(block))  # phase inside a block
    cos, sin = np.cos(inside).astype(np.float32), np.sin(inside).astype(np.float32)
    start = np.exp(-1j * w * np.outer(np.arange(blocks) * block, ks))  # each block's own phase
    padded = np.zeros((channels, blocks * block), np.float32)
    padded[:, :frames] = audio
    for x in padded:
        x = x.reshape(blocks, block)
        z = (x @ cos.T - 1j * (x @ sin.T)) * (start / block)  # (blocks, lines) at 0 Hz
        amp = _steady(z.T).T * start.conj()
        hum = amp.real.astype(np.float32) @ cos - amp.imag.astype(np.float32) @ sin
        x -= (2.0 * amount) * hum
    return padded[:, :frames].copy()


def _steady(z: np.ndarray) -> np.ndarray:
    """The steady part of each slow amplitude (lines, blocks): Hann low-pass, then the
    running median (taken every 0.1 s: it moves slowly); back at the block rate."""
    blocks = z.shape[-1]
    hann = np.hanning(round(SMOOTH_S * BLOCKS_PER_S) + 1)
    hann /= hann.sum()
    half = round(MEDIAN_S * BLOCKS_PER_S / DECIMATE / 2)
    # at the ends the window is cut short and renormalised: repeating the edge value would
    # repeat the line's mirror image (at -2 x its frequency) that every average must cancel
    weight = np.convolve(np.ones(blocks), hann, mode="same")

    def part(v: np.ndarray) -> np.ndarray:
        v = signal.oaconvolve(v, hann[None], mode="same", axes=1) / weight
        v = np.pad(v[:, ::DECIMATE], ((0, 0), (half, half)), mode="edge")
        windows = sliding_window_view(v, 2 * half + 1, axis=1)[:, ::MEDIAN_HOP]
        median = np.median(windows, axis=2)
        at = np.arange(median.shape[1]) * MEDIAN_HOP * DECIMATE  # in blocks
        return np.stack([np.interp(np.arange(blocks), at, r) for r in median])

    return part(z.real) + 1j * part(z.imag)
