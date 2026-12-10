"""EQ 8: eight bands, each a cut, shelf, bell or notch (the Audio EQ Cookbook biquads).

All active bands run as one ``sosfilt`` call with carried state, so any block size gives the
same result. A band at 0 dB (or switched off) is skipped, so a flat EQ costs nothing.
While a frequency, gain or Q glides, the coefficients step every ``STEP`` samples (tiny
steps: no zipper). Switching a band on/off or changing its type renders the block both ways
and crossfades, like changing the reverb type.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

import numpy as np
from scipy.signal import sosfilt

from dawvas.fx.base import Effect
from dawvas.fx.params import ParamSpec

BANDS = 8
STEP = 64  # samples between coefficient updates while something glides (128 zippers)
TYPES = (
    "corta-graves 48",
    "corta-graves 12",
    "grave (prateleira)",
    "sino",
    "rejeita (notch)",
    "agudo (prateleira)",
    "corta-agudos 12",
    "corta-agudos 48",
)
LOW48, LOW12, LOW_SHELF, BELL, NOTCH, HIGH_SHELF, HIGH12, HIGH48 = range(len(TYPES))
GAIN_TYPES = frozenset({LOW_SHELF, BELL, HIGH_SHELF})  # the others ignore the gain
STEEP_TYPES = frozenset({LOW48, HIGH48})  # 4 sections (Butterworth Qs), the Q is ignored
BUTTER8_Q = 1.0 / (2.0 * np.cos(np.arange(1, 8, 2) * np.pi / 16))  # 8th-order Butterworth
GAIN_DB = 15.0
# Q above these makes shelves/cuts ring (+38 dB at Q 18): bells and notches keep all of it
MAX_Q = {LOW12: 4.0, HIGH12: 4.0, LOW_SHELF: 2.0, HIGH_SHELF: 2.0}
# (type, frequency, Q, on) of each band in a fresh EQ: flat, cuts off
DEFAULTS = (
    (LOW12, 40.0, 0.71, False),
    (LOW_SHELF, 100.0, 0.71, True),
    (BELL, 250.0, 1.0, True),
    (BELL, 600.0, 1.0, True),
    (BELL, 1500.0, 1.0, True),
    (BELL, 3500.0, 1.0, True),
    (HIGH_SHELF, 8000.0, 0.71, True),
    (HIGH12, 16000.0, 0.71, False),
)


def band_specs(band: int) -> tuple[ParamSpec, ParamSpec, ParamSpec]:
    _, freq, q, _ = DEFAULTS[band]
    k = f"b{band + 1}_"
    return (
        ParamSpec(k + "freq", "FREQ", 20.0, 20000.0, freq, "log", "Hz"),
        ParamSpec(k + "gain", "GANHO", -GAIN_DB, GAIN_DB, 0.0, "lin", "dB"),
        ParamSpec(k + "q", "Q", 0.1, 18.0, q, "log"),
    )


def switches(params: Mapping[str, float]) -> tuple[tuple[bool, int], ...]:
    """(on, type) of every band, from flat model params (missing keys: the defaults)."""
    return tuple(
        (
            bool(params.get(f"b{b + 1}_on", float(DEFAULTS[b][3]))),
            int(params.get(f"b{b + 1}_type", float(DEFAULTS[b][0]))) % len(TYPES),
        )
        for b in range(BANDS)
    )


def coefficients(
    kind: int, freq: np.ndarray, gain_db: np.ndarray, q: np.ndarray, rate: int
) -> np.ndarray:
    """Normalized biquads for arrays of (freq, gain, Q): shape (len, sections, 6)."""
    freq = np.minimum(np.asarray(freq, np.float64), 0.45 * rate)
    if kind in STEEP_TYPES:  # 4 Butterworth sections at the same frequency
        n = freq.size
        sections = coefficients(
            LOW12 if kind == LOW48 else HIGH12,
            np.repeat(freq, 4),
            np.zeros(4 * n),
            np.tile(BUTTER8_Q, n),
            rate,
        )
        return sections.reshape(n, 4, 6)
    q = np.minimum(np.asarray(q, np.float64), MAX_Q.get(kind, np.inf))
    w = 2.0 * np.pi * freq / rate
    cos, alpha = np.cos(w), np.sin(w) / (2.0 * q)
    a = 10.0 ** (np.asarray(gain_db, np.float64) / 40.0)
    one = np.ones_like(w)
    if kind == LOW12:  # cuts the lows: a high-pass
        b = ((1 + cos) / 2, -(1 + cos), (1 + cos) / 2)
        den = (1 + alpha, -2 * cos, 1 - alpha)
    elif kind == HIGH12:  # a low-pass
        b = ((1 - cos) / 2, 1 - cos, (1 - cos) / 2)
        den = (1 + alpha, -2 * cos, 1 - alpha)
    elif kind == NOTCH:
        b = (one, -2 * cos, one)
        den = (1 + alpha, -2 * cos, 1 - alpha)
    elif kind == BELL:
        b = (1 + alpha * a, -2 * cos, 1 - alpha * a)
        den = (1 + alpha / a, -2 * cos, 1 - alpha / a)
    else:  # shelves
        s = 2 * np.sqrt(a) * alpha
        sign = 1.0 if kind == LOW_SHELF else -1.0
        b = (
            a * ((a + 1) - sign * (a - 1) * cos + s),
            sign * 2 * a * ((a - 1) - sign * (a + 1) * cos),
            a * ((a + 1) - sign * (a - 1) * cos - s),
        )
        den = (
            (a + 1) + sign * (a - 1) * cos + s,
            -sign * 2 * ((a - 1) + sign * (a + 1) * cos),
            (a + 1) + sign * (a - 1) * cos - s,
        )
    sos = np.stack([*b, *den], axis=-1) / den[0][..., None]
    return sos[:, None, :]


def response(params: Mapping[str, float], freqs: np.ndarray, rate: int) -> np.ndarray:
    """The EQ's gain in dB at ``freqs`` (for the curve on the pedal)."""
    z = np.exp(-1j * 2 * np.pi * np.asarray(freqs) / rate)
    total = np.zeros(len(freqs))
    for band, (on, kind) in enumerate(switches(params)):
        freq, gain, q = (params.get(s.name, s.default) for s in band_specs(band))
        if not on or (kind in GAIN_TYPES and gain == 0.0):
            continue
        for s in coefficients(kind, np.array([freq]), np.array([gain]), np.array([q]), rate)[0]:
            h = (s[0] + s[1] * z + s[2] * z * z) / (s[3] + s[4] * z + s[5] * z * z)
            total += 20 * np.log10(np.maximum(np.abs(h), 1e-9))
    return total


class Eq(Effect):
    kind = "eq"
    title = "EQ 8"
    SPECS = tuple(spec for band in range(BANDS) for spec in band_specs(band))
    EXTRA: ClassVar[dict[str, float]] = {  # set by the pedal's curve, not by knobs
        f"b{b + 1}_{key}": float(DEFAULTS[b][i])
        for b in range(BANDS)
        for key, i in (("on", 3), ("type", 0))
    }

    def __init__(self, rate: int) -> None:
        super().__init__(rate)
        self._shape = self._next = switches({})
        self.reset()

    def reset(self) -> None:
        self._z = np.zeros((BANDS * 4, 2, 2))  # band b: rows 4b.. (as many as it has sections)
        self._static_key: tuple | None = None
        self._static: tuple[np.ndarray, np.ndarray] | None = None

    def set_targets(self, values: Mapping[str, float], bypass: bool, immediate: bool) -> None:
        super().set_targets(values, bypass, immediate)
        self._next = switches(values)  # one tuple: swapped atomically for the audio thread
        if immediate:
            self._shape = self._next

    def _process(self, block: np.ndarray) -> np.ndarray:
        n = block.shape[1]
        moves = [self.params[s.name].step(n, self.rate) for s in self.SPECS]
        start = np.array([m[0] for m in moves]).reshape(BANDS, 3)
        end = np.array([m[1] for m in moves]).reshape(BANDS, 3)
        x = block.astype(np.float64)
        old, new = self._shape, self._next
        if new == old:
            return self._render(x, old, start, end, self._z).astype(np.float32)
        self._shape = new
        before = self._render(x, old, start, end, self._z.copy())
        for band in range(BANDS):
            if new[band] != old[band]:
                self._z[4 * band : 4 * band + 4] = 0.0  # a new filter starts from silence
        after = self._render(x, new, start, end, self._z)
        fade = np.linspace(0.0, 1.0, n + 1)[1:]
        return (before + (after - before) * fade).astype(np.float32)

    def _render(
        self, x: np.ndarray, shape, start: np.ndarray, end: np.ndarray, z: np.ndarray
    ) -> np.ndarray:
        """``x`` through the active bands; their states in ``z`` are updated in place."""
        active = [
            b
            for b, (on, kind) in enumerate(shape)
            if on and not (kind in GAIN_TYPES and start[b, 1] == end[b, 1] == 0.0)
        ]
        n = x.shape[1]
        moving = not np.array_equal(start[active], end[active])
        key = (tuple(active), tuple(shape[b][1] for b in active), end[active].tobytes())
        if moving or key != self._static_key:
            cuts = np.arange(STEP, n + STEP, STEP).clip(max=n) if moving else np.array([n])
            sos, rows = self._sections(shape, active, start, end, cuts / n)
            idle = np.setdiff1d(np.arange(BANDS * 4), rows)
            z[idle] = 0.0  # a flat or switched-off biquad's true state is zero
            if not moving:  # kept until a knob moves: a still EQ is just the filtering
                self._static_key, self._static = key, (sos, rows)
        else:
            cuts = (n,)
            sos, rows = self._static
        if not active:
            return x
        state = z[rows]
        y = np.empty_like(x)
        a = 0
        for piece, b_end in enumerate(cuts):
            y[:, a:b_end], state = sosfilt(sos[piece], x[:, a:b_end], zi=state)
            a = b_end
        z[rows] = state
        return y

    def _sections(
        self, shape, active: list[int], start: np.ndarray, end: np.ndarray, at: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Biquads of the active bands at the fractions ``at`` of the block: (pieces,
        sections, 6), and the rows of their states in ``z``."""
        sos, rows = [np.empty((at.size, 0, 6))], [np.empty(0, int)]
        for b in active:
            if np.array_equal(start[b], end[b]):  # this band is still: once for all pieces
                band = coefficients(shape[b][1], *end[b, :, None], self.rate)
                band = np.broadcast_to(band, (at.size, *band.shape[1:]))
            else:
                freq, gain, q = (start[b, i] + (end[b, i] - start[b, i]) * at for i in range(3))
                band = coefficients(shape[b][1], freq, gain, q, self.rate)
            sos.append(band)
            rows.append(4 * b + np.arange(band.shape[1]))
        return np.concatenate(sos, axis=1), np.concatenate(rows)
