"""LIMPA VIOLÃO: background noise, finger squeaks and mains hum out of a guitar take (offline).

1. hum: the 50/60 Hz series is found and notched out, very narrow (``hum.py``), ZUMBIDO dB;
2. noise: the floor follows the recording (``noise.py``), with the strings' partials flattened
   first (a chord rings for seconds, but its partials are narrow peaks, noise is flat); a gate
   down to -RUÍDO dB that closes slowly, so the tail of a note fades instead of being chopped;
3. squeaks: a jump of the treble (1.5-8 kHz) over what it was just before, with no attack in
   the strings' own range (80-1400 Hz) under it, is a finger sliding on a wound string: the
   excess is taken out (up to RANGIDO dB). Plucks and strums always bring an attack down low.

"ouvir: o que sai" plays the original minus the cleaned take.
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import ndimage

from dawvas.clean import common
from dawvas.clean import noise as tracker
from dawvas.clean.common import CHUNK, TINY, Progress
from dawvas.clean.hum import find_hum, remove_hum
from dawvas.clean.stft import BINS, HOP, Stft, bin_of
from dawvas.fx.params import ParamSpec

# a guitar rings all the time and its partials are too dense to see between: the floor is
# looked for over a longer stretch (a count-in, a stop, the end) than for a voice
NOISE_WINDOW_S = 10.0
PEAK_DB = 6.0  # a partial stands this far over the average of its neighbourhood
OVERSUBTRACT = (1.5, 4.0)  # gentler than the voice: note tails live near the noise
FALL_DB_PER_S = 40.0  # how fast the gate may close (a note's tail fades, never chops)
MAX_FALL_FRAMES = 72  # frames to fall the knob's full 30 dB at that speed
STRINGS = (80.0, 1400.0)  # where a pluck always shows an attack
TREBLE = (1500.0, 8000.0)  # where a squeak lives
ATTACK_DB = 6.0  # the strings' band rising this much in 50 ms is a pluck or a strum
ATTACK_HOLD_S = 0.15  # the treble right after an attack belongs to it
BEFORE_S = 0.5  # "what the treble was just before"
TOLERANCE_DB = 3.0  # treble wobbling this much over that is still the guitar ringing
HIGHPASS_HZ = 55.0  # under the low E (82 Hz) and a drop D (73 Hz)


class GuitarClean:
    kind = "guitar_clean"
    title = "LIMPA VIOLÃO"
    VERSION = 1  # bump whenever the output changes: it is part of the cache key
    SPECS = (
        ParamSpec("noise", "RUÍDO", 0.0, 30.0, 15.0, unit="dB"),
        ParamSpec("squeak", "RANGIDO", 0.0, 24.0, 12.0, unit="dB"),
        ParamSpec("hum", "ZUMBIDO", 0.0, 30.0, 24.0, unit="dB"),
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
        original = np.asarray(audio, np.float32)
        x = original
        if values["hum"] > 0 and (hum := find_hum(x.mean(axis=0), rate)) is not None:
            x = remove_hum(x, rate, *hum, 1.0 - 10.0 ** (-values["hum"] / 20.0))
        progress(0.1)
        mid = Stft(x.mean(axis=0, keepdims=True))
        feats, coarse = _features(mid, rate, lambda v: progress(0.1 + 0.25 * v))
        quiet = common.quiet_profile(mid, feats["level"])
        del mid
        if quiet is None:  # digital silence
            return np.zeros_like(original) if listen else original.copy()
        free = np.zeros(len(coarse), bool)  # nothing skipped: the partials are flattened instead
        noise = tracker.track(_flatten_partials(coarse), rate, quiet, free, NOISE_WINDOW_S)
        del coarse
        progress(0.4)
        treble = noise[:, bin_of(TREBLE[0], rate) : bin_of(TREBLE[1], rate)].sum(1, keepdims=True)
        feats["noise_treble"] = tracker.at_frames(treble, 0, len(feats["level"]))[:, 0]
        squeak = _squeak_gains(feats, rate, values["squeak"])
        hpf = common.highpass(rate, HIGHPASS_HZ)
        top = common.ramp(rate, 1200.0, 1600.0)
        floor = 10.0 ** (-values["noise"] / 20.0)
        lo, hi = OVERSUBTRACT
        over = lo + (hi - lo) * values["noise"] / cls.SPECS[0].maximum
        fall = FALL_DB_PER_S * HOP / rate

        def make_mask(spectra: np.ndarray, c0: int, c1: int) -> np.ndarray:
            if floor < 1.0:
                gate = common.gate(spectra, tracker.at_frames(noise, c0, c1), floor, over)
                mask = _slow_close(gate, fall)
            else:
                mask = np.ones((c1 - c0, BINS), np.float32)
            mask *= 1.0 - (1.0 - squeak[c0:c1, None]) * top
            mask *= hpf
            return mask

        cleaned = common.apply_masks(x, make_mask, MAX_FALL_FRAMES, progress, 0.4)
        return original - cleaned if listen else cleaned


def _features(mid: Stft, rate: int, progress: Progress) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Per-frame level, strings-band and treble levels; the coarse power for the tracker."""
    lo, hi = bin_of(80.0, rate), bin_of(12000.0, rate)
    s0, s1 = bin_of(STRINGS[0], rate), bin_of(STRINGS[1], rate)
    t0, t1 = bin_of(TREBLE[0], rate), bin_of(TREBLE[1], rate)
    feats = {k: np.zeros(mid.count, np.float32) for k in ("level", "strings", "treble")}
    coarse = []
    for a in range(0, mid.count, CHUNK):
        b = min(a + CHUNK, mid.count)
        power = np.abs(mid.spectra(a, b)[0]) ** 2
        coarse.append(tracker.coarse(power))
        feats["level"][a:b] = power[:, lo:hi].sum(axis=1)
        feats["strings"][a:b] = power[:, s0:s1].sum(axis=1)
        feats["treble"][a:b] = power[:, t0:t1].sum(axis=1)
        progress(b / mid.count)
    return feats, np.concatenate(coarse)


def _flatten_partials(coarse: np.ndarray) -> np.ndarray:
    """The coarse power with every narrow peak (a string's partial) replaced by the level of
    its neighbourhood, so a chord ringing for seconds is not taken for noise."""
    db = 10.0 * np.log10(ndimage.uniform_filter1d(coarse, 3, axis=1) + TINY)
    around = ndimage.uniform_filter1d(db, 17, axis=1, mode="nearest")
    peaks = ndimage.binary_dilation(db > around + PEAK_DB, np.ones((1, 3), bool))
    valleys = ndimage.minimum_filter1d(db, 17, axis=1, mode="nearest")  # between the partials
    return np.where(peaks, 10.0 ** (valleys / 10.0), coarse).astype(np.float32)


def _squeak_gains(feats: dict[str, np.ndarray], rate: int, depth_db: float) -> np.ndarray:
    """Per-frame gain for the treble: the excess of a squeak over what was just before."""
    frames = len(feats["level"])
    if depth_db <= 0:
        return np.ones(frames, np.float32)
    hop_s = HOP / rate
    strings = 10.0 * np.log10(feats["strings"] + TINY)
    treble = 10.0 * np.log10(feats["treble"] + TINY)
    noise = 10.0 * np.log10(feats["noise_treble"] + TINY)

    def past_min(x: np.ndarray, seconds: float) -> np.ndarray:
        n = max(1, round(seconds / hop_s))
        padded = np.concatenate([np.full(n, x[0]), x[:-1]])  # frames t-n .. t-1
        return sliding_window_view(padded, n).min(axis=1)

    attack = strings - past_min(strings, 0.05) > ATTACK_DB
    hold = max(1, round(ATTACK_HOLD_S / hop_s))
    padded = np.concatenate([np.zeros(hold - 1, bool), attack, [False]])
    after_attack = sliding_window_view(padded, hold + 1).any(axis=1)  # 1 frame before .. hold after
    excess = treble - np.maximum(past_min(treble, BEFORE_S), noise) - TOLERANCE_DB
    cut = np.clip(excess, 0.0, depth_db) * ~after_attack
    cut = ndimage.uniform_filter1d(cut, 3)
    return (10.0 ** (-cut / 20.0)).astype(np.float32)


def _slow_close(gain: np.ndarray, fall_db: float) -> np.ndarray:
    """The gain may rise at once but falls at most ``fall_db`` per frame (in time order).
    Doubling trick: each pass looks twice as far back, so log2(frames) passes are exact."""
    db = 20.0 * np.log10(np.maximum(gain, TINY))
    reach = 1
    while reach < MAX_FALL_FRAMES:
        np.maximum(db[reach:], db[:-reach] - reach * fall_db, out=db[reach:])
        reach *= 2
    return (10.0 ** (db / 20.0)).astype(np.float32)
