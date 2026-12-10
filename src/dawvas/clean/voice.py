"""LIMPA VOZ: background noise, breaths and harsh "s" out of a vocal take (offline).

Works on the whole file, over the STFT of the mid (channel average) signal:

1. per-frame features: level, pitch strength (sung/spoken = voiced), brightness;
2. noise: a floor that follows the recording over time (``noise.py``), never under the
   median spectrum of the quietest frames;
3. one mask for every channel: a spectral gate down to -RUÍDO dB under that noise, quiet
   unvoiced runs between phrases turned down by RESPIRO dB, the top of bright unvoiced
   frames ("s", "x") down by up to SIBILÂNCIA dB, and a fixed 80 Hz high-pass.

"ouvir: o que sai" plays ``1 - mask``: only what is being taken out, to tune the knobs.
"""

from __future__ import annotations

import numpy as np
import scipy.fft
from scipy import ndimage

from dawvas.clean import common
from dawvas.clean import noise as tracker
from dawvas.clean.common import CHUNK, TINY, Progress
from dawvas.clean.stft import BINS, N_FFT, WINDOW, Stft, bin_of
from dawvas.fx.params import ParamSpec

CONTEXT = 4  # extra frames each side, so the smoothing has no seams between chunks
# how far over the noise something must be to stay untouched: grows with the RUÍDO knob, so a
# little RUÍDO is gentle and a lot also clamps down on what is only a bit above the noise
# (room tails, noise that wobbles)
OVERSUBTRACT = (2.0, 6.0)
VOICED = 0.45  # pitch strength above which a frame is sung/spoken
BREATH_BELOW_DB = 8.0  # a breath is at least this much quieter than the voice around it
BREATH_ABOVE_NOISE_DB = 6.0
BREATH_MIN_S = 0.1  # shorter unvoiced runs are consonants
VOICE_AROUND_S = 3.0  # window for "the voice around it"
HIGHPASS_HZ = 80.0


class VoiceClean:
    kind = "voice_clean"
    title = "LIMPA VOZ"
    VERSION = 5  # bump whenever the output changes: it is part of the cache key
    SPECS = (
        ParamSpec("noise", "RUÍDO", 0.0, 30.0, 18.0, unit="dB"),
        ParamSpec("breath", "RESPIRO", 0.0, 30.0, 15.0, unit="dB"),
        ParamSpec("sibilance", "SIBILÂNCIA", 0.0, 12.0, 4.0, unit="dB"),
    )
    SWITCH = ("listen", "ouvir", ("limpo", "o que sai"))

    @classmethod
    def process(
        cls, audio: np.ndarray, rate: int, params: dict[str, float], progress: Progress
    ) -> np.ndarray:
        """``audio`` (channels, frames) -> cleaned copy, same shape, float32.
        ``progress(0..1)`` is called along the way and may raise to cancel."""
        values = {s.name: s.clamp(params.get(s.name, s.default)) for s in cls.SPECS}
        listen = params.get("listen", 0.0) >= 0.5
        mid = Stft(np.asarray(audio, np.float32).mean(axis=0, keepdims=True))
        feats, coarse = _features(mid, rate, lambda x: progress(0.3 * x))
        quiet = common.quiet_profile(mid, feats["level"])
        del mid
        if quiet is None:  # digital silence
            return np.zeros_like(audio, np.float32) if listen else np.array(audio, np.float32)
        pitched = tracker.coarse((feats["pitch"] >= VOICED)[:, None].astype(np.float32))[:, 0] > 0.5
        noise = tracker.track(coarse, rate, quiet, pitched)
        del coarse
        progress(0.35)
        band = noise[:, bin_of(100.0, rate) : bin_of(12000.0, rate)].sum(axis=1, keepdims=True)
        feats["noise"] = tracker.at_frames(band, 0, len(feats["level"]))[:, 0]
        breath, sib = _frame_gains(feats, rate, values)
        hpf = common.highpass(rate, HIGHPASS_HZ)
        top = common.ramp(rate, 3000.0, 5000.0)
        floor = 10.0 ** (-values["noise"] / 20.0)
        lo, hi = OVERSUBTRACT
        over = lo + (hi - lo) * values["noise"] / cls.SPECS[0].maximum

        def make_mask(spectra: np.ndarray, c0: int, c1: int) -> np.ndarray:
            if floor < 1.0:
                mask = common.gate(spectra, tracker.at_frames(noise, c0, c1), floor, over)
            else:
                mask = np.ones((c1 - c0, BINS), np.float32)
            mask *= breath[c0:c1, None]
            mask *= 1.0 - (1.0 - sib[c0:c1, None]) * top
            mask *= hpf
            return 1.0 - mask if listen else mask

        return common.apply_masks(audio, make_mask, CONTEXT, progress, 0.35)


def _features(mid: Stft, rate: int, progress: Progress) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Per-frame features, and the coarse power spectrogram the noise tracker needs."""
    lo, hi, bright = bin_of(100.0, rate), bin_of(12000.0, rate), bin_of(4500.0, rate)
    pitch_top = bin_of(5000.0, rate)
    freqs = (np.arange(BINS) * rate / N_FFT)[lo:hi].astype(np.float32)
    min_lag, max_lag = rate // 1000, rate // 50  # pitch from 50 Hz to 1 kHz
    window_ac = scipy.fft.irfft(np.abs(scipy.fft.rfft(WINDOW)) ** 2)[: max_lag + 1]
    window_ac = (window_ac / window_ac[0]).astype(np.float32)
    feats = {k: np.zeros(mid.count, np.float32) for k in ("level", "bright", "centroid", "pitch")}
    coarse = []
    for a in range(0, mid.count, CHUNK):  # CHUNK is a multiple of tracker.DECIMATE
        b = min(a + CHUNK, mid.count)
        power = np.abs(mid.spectra(a, b)[0]) ** 2
        coarse.append(tracker.coarse(power))
        band = power[:, lo:hi]
        level = band.sum(axis=1)
        feats["level"][a:b] = level
        feats["bright"][a:b] = power[:, bright:hi].sum(axis=1) / np.maximum(level, TINY)
        feats["centroid"][a:b] = (band * freqs).sum(axis=1) / np.maximum(level, TINY)
        power[:, :lo] = 0.0
        power[:, pitch_top:] = 0.0
        ac = scipy.fft.irfft(power, n=N_FFT, axis=1)[:, : max_lag + 1]
        ac = ac / np.maximum(ac[:, :1], TINY) / window_ac
        feats["pitch"][a:b] = ac[:, min_lag:].max(axis=1)
        progress(b / mid.count)
    return feats, np.concatenate(coarse)


def _frame_gains(
    feats: dict[str, np.ndarray], rate: int, values: dict[str, float]
) -> tuple[np.ndarray, np.ndarray]:
    """Per-frame broadband gain (breaths) and gain for the top band (sibilance)."""
    hop_s = N_FFT / 4 / rate
    db = 10.0 * np.log10(feats["level"] + TINY)
    noise_db = 10.0 * np.log10(feats["noise"] + TINY)
    around = ndimage.maximum_filter1d(db, size=max(1, int(VOICE_AROUND_S / hop_s)))
    unvoiced = feats["pitch"] < VOICED
    audible = db > noise_db + BREATH_ABOVE_NOISE_DB

    breathy = unvoiced & audible & (db < around - BREATH_BELOW_DB) & (feats["centroid"] < 5000.0)
    breathy = ndimage.binary_closing(breathy, np.ones(3, bool))
    breathy = ndimage.binary_opening(breathy, np.ones(max(1, int(BREATH_MIN_S / hop_s)), bool))
    depth = np.clip(ndimage.distance_transform_edt(breathy) / 3.0, 0.0, 1.0)  # soft edges
    breath = 10.0 ** (-values["breath"] * depth / 20.0)

    # vowels keep well under 10 % of their energy above 4.5 kHz, an "s" most of it (a band
    # of hiss can even look periodic to the pitch test, so brightness alone decides here)
    hiss = np.clip((feats["bright"] - 0.35) / 0.3, 0.0, 1.0) * audible
    hiss = ndimage.uniform_filter1d(hiss, 3)
    sib = 10.0 ** (-values["sibilance"] * hiss / 20.0)
    return breath.astype(np.float32), sib.astype(np.float32)
