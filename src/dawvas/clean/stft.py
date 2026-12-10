"""Short-time Fourier transform for the offline cleaners.

sqrt-Hann analysis and synthesis windows at 75 % overlap: with a mask of ones the output is
the input again (to float precision). A long file is worked through in chunks of frames, so
memory stays flat whatever its length.
"""

from __future__ import annotations

import numpy as np
import scipy.fft
from numpy.lib.stride_tricks import sliding_window_view

N_FFT = 2048
HOP = N_FFT // 4
BINS = N_FFT // 2 + 1
WINDOW = np.sqrt(np.hanning(N_FFT + 1)[:-1]).astype(np.float32)  # periodic
OLA_GAIN = 2.0  # sum of the squared window over the 4 overlapping frames
LEAD = N_FFT - HOP  # zeros before the first sample, so every sample is in 4 frames


class Stft:
    """Frames of ``audio`` (channels, frames); frame ``m`` starts at sample ``m*HOP - LEAD``."""

    def __init__(self, audio: np.ndarray) -> None:
        self.length = audio.shape[1]
        self.channels = audio.shape[0]
        padded = np.pad(np.asarray(audio, np.float32), ((0, 0), (LEAD, N_FFT)))
        self.count = (self.length + LEAD) // HOP + 1
        self._frames = sliding_window_view(padded, N_FFT, axis=1)[:, ::HOP]
        self._shape = padded.shape
        self.out: np.ndarray | None = None  # only allocated when something is added

    def spectra(self, start: int, stop: int) -> np.ndarray:
        """Complex spectra of frames ``[start, stop)``: (channels, frames, BINS)."""
        return scipy.fft.rfft(self._frames[:, start:stop] * WINDOW, axis=-1)

    def spectra_at(self, frames: np.ndarray) -> np.ndarray:
        return scipy.fft.rfft(self._frames[:, frames] * WINDOW, axis=-1)

    def add(self, start: int, spectra: np.ndarray) -> None:
        """Overlap-adds the (masked) spectra of frames ``start...`` into the output."""
        frames = scipy.fft.irfft(spectra, n=N_FFT, axis=-1).astype(np.float32)
        frames *= WINDOW / OLA_GAIN
        if self.out is None:
            self.out = np.zeros(self._shape, np.float32)
        for k in range(4):  # frames k, k+4, k+8... sit end to end: one add per phase
            run = frames[:, k::4]
            if run.shape[1]:
                at = (start + k) * HOP
                self.out[:, at : at + run.shape[1] * N_FFT] += run.reshape(self.channels, -1)

    def result(self) -> np.ndarray:
        assert self.out is not None
        return self.out[:, LEAD : LEAD + self.length]


def bin_of(hz: float, rate: int) -> int:
    return min(round(hz * N_FFT / rate), BINS - 1)
