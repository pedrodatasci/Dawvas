"""A synthetic acoustic guitar take with known parts, for the LIMPA VIOLÃO tests.

1 s of room before playing, E minor strummed at 1.0 s, a finger squeak at 3.2-3.4 s while it
still rings, A minor at 3.5 s, then it fades out; hiss 55 dB under the strums and mains hum
(60 Hz series) throughout.
"""

import numpy as np
from scipy import signal

RATE = 48000
SECONDS = 10.0
EM = (82.41, 123.47, 164.81, 196.0, 246.94, 329.63)
AM = (110.0, 164.81, 220.0, 261.63, 329.63)
SPANS = {
    "room": (0.1, 0.9),
    "body": (1.2, 2.5),
    "tail": (2.6, 3.15),
    "squeak": (3.22, 3.38),
    "attack": (3.5, 3.56),
}


def _strum(t: np.ndarray, start: float, notes, rng) -> np.ndarray:
    out = np.zeros_like(t)
    for i, f in enumerate(notes):
        t0 = start + 0.008 * i
        a = int(np.ceil(t0 * RATE))
        for k in range(1, 25):
            if f * k > 10000:
                break
            decay = 1.6 / (1 + 0.35 * k)
            b = min(t.size, a + int(10 * decay * RATE))  # until it is 87 dB down
            tt = t[a:b] - t0
            out[a:b] += np.sin(2 * np.pi * f * k * tt) * np.exp(-tt / decay) / k
        out[a : a + 150] += rng.standard_normal(150) * np.hanning(150) * 0.6  # the pick
    return out


def guitar_take(seed: int = 0) -> dict[str, np.ndarray]:
    """Parts ("guitar", "squeak", "hiss", "hum") and their sum ("mix"), each (1, frames)."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(SECONDS * RATE)) / RATE
    guitar = _strum(t, 1.0, EM, rng) + _strum(t, 3.5, AM, rng)
    guitar *= 0.08
    a, b = int(3.2 * RATE), int(3.4 * RATE)
    sos = signal.butter(4, [1800, 5000], "bandpass", fs=RATE, output="sos")
    band = signal.sosfilt(sos, rng.standard_normal(b - a))
    glide = np.sin(2 * np.pi * np.cumsum(np.linspace(2000, 3200, b - a)) / RATE)
    squeak = np.zeros_like(t)
    squeak[a:b] = (band / np.std(band) + glide) * np.hanning(b - a) * 0.01
    hum = sum(np.sin(2 * np.pi * 60.02 * k * t + k) / k for k in (1, 2, 3, 5)) * 0.0015
    parts = {
        "guitar": guitar,
        "squeak": squeak,
        "hiss": 0.08 * 10 ** (-55 / 20) * rng.standard_normal(t.size),
        "hum": hum,
    }
    parts["mix"] = sum(parts.values())
    return {k: v.astype(np.float32)[None] for k, v in parts.items()}


def rms_db(x: np.ndarray, span, band=None) -> float:
    seg = x[..., int(span[0] * RATE) : int(span[1] * RATE)].astype(np.float64)
    if band is not None:
        sos = signal.butter(6, band, "bandpass", fs=RATE, output="sos")
        seg = signal.sosfiltfilt(sos, seg)
    return float(10 * np.log10(np.mean(seg**2) + 1e-30))
