"""A synthetic vocal take with known parts, for the cleaner tests.

0.0-1.5 s sung (a harmonic tone with vibrato) · 1.5-2.5 s gap with a breath at 1.9-2.3 ·
2.5-4.0 s sung with an "s" at 3.0-3.12 · constant background hiss 45 dB under the voice.
"""

import numpy as np
from scipy import signal

RATE = 48000
NOISE_DB = -45.0
SPANS = {
    "voice": (0.3, 1.2),
    "gap": (1.55, 1.85),
    "breath": (2.0, 2.2),
    "sibilant": (3.02, 3.1),
    "voice2": (2.7, 2.95),
}


def _band_noise(rng, n: int, lo: float, hi: float) -> np.ndarray:
    sos = signal.butter(4, [lo, hi], "bandpass", fs=RATE, output="sos")
    x = signal.sosfilt(sos, rng.standard_normal(n))
    return x / np.sqrt(np.mean(x**2))


def voice_take(seed: int = 0) -> dict[str, np.ndarray]:
    """Parts separately ("voice", "breath", "sibilant", "noise") and their sum ("mix"),
    each (1, frames) float32."""
    rng = np.random.default_rng(seed)
    t = np.arange(4 * RATE) / RATE
    f0 = 196.0 * (1 + 0.01 * np.sin(2 * np.pi * 5.5 * t))
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    tone = sum(np.sin(k * phase) / k for k in range(1, 25) if k * 196 < 10000)
    sung = ((t < 1.5) | ((t >= 2.5) & ~((t >= 3.0) & (t < 3.12)))).astype(float)
    sung = np.convolve(sung, np.hanning(960) / np.hanning(960).sum(), "same")  # 10 ms ramps
    voice = 0.3 * tone / np.sqrt(np.mean(tone**2)) * sung

    def burst(start: float, stop: float, lo: float, hi: float, db: float) -> np.ndarray:
        out = np.zeros_like(t)
        a, b = int(start * RATE), int(stop * RATE)
        out[a:b] = _band_noise(rng, b - a, lo, hi) * np.hanning(b - a) * 0.3 * 10 ** (db / 20)
        return out

    parts = {
        "voice": voice,
        "breath": burst(1.9, 2.3, 600, 3500, -22.0),
        "sibilant": burst(3.0, 3.12, 5000, 11000, -4.0),
        "noise": 0.3 * 10 ** (NOISE_DB / 20) * rng.standard_normal(t.size),
    }
    parts["mix"] = sum(parts.values())
    return {k: v.astype(np.float32)[None] for k, v in parts.items()}


def rms_db(x: np.ndarray, span: tuple[float, float], band: tuple[float, float] | None = None):
    seg = x[..., int(span[0] * RATE) : int(span[1] * RATE)].astype(np.float64)
    if band is not None:
        sos = signal.butter(6, band, "bandpass", fs=RATE, output="sos")
        seg = signal.sosfiltfilt(sos, seg)
    return 10 * np.log10(np.mean(seg**2) + 1e-30)
