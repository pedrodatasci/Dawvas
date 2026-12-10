"""What every cleaner shares: the masking pass over the STFT, the quiet profile, the gate."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from scipy import ndimage

from dawvas.clean.stft import BINS, N_FFT, Stft

Progress = Callable[[float], None]
MaskMaker = Callable[[np.ndarray, int, int], np.ndarray]  # (spectra, c0, c1) -> (c1-c0, BINS)

CHUNK = 256  # frames per step (~2.7 s at 48 kHz); a multiple of noise.DECIMATE
QUIET_PERCENTILE = 10  # the quietest 10 % of the frames hold the quiet profile
QUIET_FRAMES = 1500  # at most this many frames go into it
TINY = 1e-20


def apply_masks(
    audio: np.ndarray, make_mask: MaskMaker, context: int, progress: Progress, start: float
) -> np.ndarray:
    """Masks every channel's STFT with ``make_mask`` (it sees ``context`` extra frames on each
    side, so smoothing has no seams between chunks). Progress runs from ``start`` to 1."""
    st = Stft(audio)
    for a in range(0, st.count, CHUNK):
        b = min(a + CHUNK, st.count)
        c0, c1 = max(a - context, 0), min(b + context, st.count)
        spectra = st.spectra(c0, c1)
        mask = make_mask(spectra, c0, c1)
        k = a - c0
        st.add(a, spectra[:, k : k + b - a] * mask[k : k + b - a].astype(np.float32))
        progress(start + (1.0 - start) * b / st.count)
    return st.result().copy()


def quiet_profile(mid: Stft, level: np.ndarray) -> np.ndarray | None:
    """Mean noise power per bin, from the median of the quietest (non-silent) frames;
    None for digital silence."""
    if not level.size or level.max() <= 0:
        return None
    valid = level > level.max() * 1e-10
    quiet = np.flatnonzero(valid & (level <= np.percentile(level[valid], QUIET_PERCENTILE)))
    quiet = quiet[:: max(1, len(quiet) // QUIET_FRAMES)]
    power = np.concatenate(
        [np.abs(mid.spectra_at(quiet[i : i + CHUNK])[0]) ** 2 for i in range(0, len(quiet), CHUNK)]
    )
    return (np.median(power, axis=0) / np.log(2.0)).astype(np.float32)  # median -> mean


def gate(spectra: np.ndarray, noise: np.ndarray, floor: float, over: float) -> np.ndarray:
    """Spectral subtraction gain, smoothed in time and frequency (no "musical noise"):
    1 well above ``over`` x the noise, down to ``floor`` at the noise."""
    power = np.abs(spectra.mean(axis=0)) ** 2
    power = ndimage.uniform_filter(power, (3, 5), mode="nearest")
    gain = np.sqrt(np.clip(1.0 - over * noise / np.maximum(power, TINY), 0.0, 1.0))
    gain = ndimage.uniform_filter(gain, (3, 3), mode="nearest")
    return np.maximum(gain, floor)


def highpass(rate: int, hz: float) -> np.ndarray:
    """Zero-phase 4th-order-like high-pass, as a gain per bin."""
    freqs = np.arange(BINS) * rate / N_FFT
    with np.errstate(divide="ignore"):
        return (1.0 / np.sqrt(1.0 + (hz / freqs) ** 8)).astype(np.float32)


def ramp(rate: int, lo_hz: float, hi_hz: float) -> np.ndarray:
    """Per-bin weight: 0 under ``lo_hz``, 1 over ``hi_hz``, straight in between."""
    freqs = np.arange(BINS) * rate / N_FFT
    return np.clip((freqs - lo_hz) / (hi_hz - lo_hz), 0.0, 1.0).astype(np.float32)
