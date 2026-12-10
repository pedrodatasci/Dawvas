"""Which key a voice sings in, and how far the band is tuned from A = 440 Hz.

The key: how long each note is sung (a histogram of the 12 notes), plus, with the same
weight, how loud each note is in the other tracks (the chords say more than a voice that
lives between the notes: Polly kurt's separated voice alone looked like Lá menor, with the
guitar it is Sol maior = Mi menor's notes), matched against the major and minor key
profiles of Krumhansl & Kessler; the best of the 24 wins. The tuning:
the spectral peaks of the other tracks (guitar...), each one's distance to the nearest
semitone averaged around the circle (so +45 and -55 cents agree), weighted by loudness.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import stft

from dawvas.clean import pitch

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
PROFILES = (MAJOR, MINOR)  # in the order of tuner.SCALES
SECONDS = 90  # of each track, for the tuning
N_FFT = 16384  # 0.34 s: peaks sharp enough to read cents
BAND_HZ = (80.0, 1500.0)
PEAK_FLOOR = 0.05  # of the frame's loudest peak
AGREEMENT = 0.2  # how much the peaks must agree on an offset before it is believed


def estimate_key(
    voice: np.ndarray,
    rate: int,
    reference_cents: float = 0.0,
    others: list[np.ndarray] | None = None,
):
    """(key 0..11 with 0 = Dó, scale index, confidence 0..1), or None without singing.
    ``others``: the band's other tracks, whose notes count as much as the voice's."""
    f0 = pitch.track(np.asarray(voice, np.float32).reshape(-1, voice.shape[-1]).mean(0), rate)
    sung = f0 > 0
    if sung.sum() < 100:  # half a second of singing
        return None
    midi = 69 + 12 * np.log2(f0[sung] / 440.0) - reference_cents / 100
    histogram = np.bincount(np.round(midi).astype(np.int64) % 12, minlength=12).astype(float)
    histogram /= histogram.sum()
    semis, weights = _peaks(others or [], rate)
    if weights.sum() > 0:
        notes = np.round(semis - reference_cents / 100).astype(np.int64) % 12
        band = np.bincount(notes, weights=weights, minlength=12)
        histogram += band / band.sum()
    scores = np.array(
        [[np.corrcoef(histogram, np.roll(p, k))[0, 1] for k in range(12)] for p in PROFILES]
    )
    scale, key = np.unravel_index(np.argmax(scores), scores.shape)
    return int(key), int(scale), float(scores[scale, key])


def estimate_reference(tracks: list[np.ndarray], rate: int) -> float:
    """Cents the band is tuned off A = 440 Hz (0 when the peaks do not agree)."""
    semis, w = _peaks(tracks, rate)
    if w.sum() == 0:
        return 0.0
    total = np.sum(w * np.exp(2j * np.pi * semis))
    if abs(total) / w.sum() < AGREEMENT:
        return 0.0
    return float(np.angle(total) / (2 * np.pi) * 100)


def _peaks(tracks: list[np.ndarray], rate: int) -> tuple[np.ndarray, np.ndarray]:
    """The spectral peaks of ``tracks`` (first SECONDS of each): MIDI numbers to a fraction
    of a cent, and their loudness."""
    found, loud = [np.zeros(0)], [np.zeros(0)]
    for audio in tracks:
        x = np.asarray(audio, np.float32).reshape(-1, audio.shape[-1])[:, : SECONDS * rate]
        if x.shape[1] < N_FFT:
            continue
        freqs, _, z = stft(x.mean(0), rate, nperseg=N_FFT, noverlap=N_FFT // 2)
        band = (freqs > BAND_HZ[0]) & (freqs < BAND_HZ[1])
        lo = np.flatnonzero(band)[0]
        mag = np.abs(z[band])
        mid = mag[1:-1]
        peak = (mid > mag[:-2]) & (mid >= mag[2:]) & (mid > PEAK_FLOOR * mag.max(axis=0))
        rows, cols = np.nonzero(peak)
        a, b, c = (np.log(mag[rows + k, cols] + 1e-12) for k in (0, 1, 2))
        bend = a - 2 * b + c
        fine = np.where(bend < 0, 0.5 * (a - c) / np.where(bend < 0, bend, -1.0), 0.0)
        hz = (lo + rows + 1 + fine) * rate / N_FFT
        found.append(69 + 12 * np.log2(hz / 440.0))
        loud.append(mag[rows + 1, cols])
    return np.concatenate(found), np.concatenate(loud)
