"""Sums clips -> tracks -> master into preallocated buffers.

The engine plays an immutable :class:`MixSnapshot`; the UI builds a new one after each
change and swaps the reference. Nothing here allocates during :meth:`Mixer.render`
(``bisect`` on lists, numpy views and ``out=`` into preallocated buffers only).

Peak meters: the callback raises ``MixSnapshot.peaks`` (one slot per project track, the last
one for the master) and the UI reads and zeroes them about 30 times a second.

Clip fades use an equal-power curve (sine); the value at in-clip frame ``p`` depends only on
``p``, so rendering in blocks of any size gives the same samples.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from itertools import accumulate
from typing import TYPE_CHECKING

import numpy as np
from pedalboard import Clipping, Compressor, Pedalboard

if TYPE_CHECKING:
    from dawvas.fx.chain import FxChain

HALF_PI = math.pi / 2
CEILING_DB = -1.0
CHANNELS = 2


@dataclass(frozen=True, slots=True, eq=False)
class PlayClip:
    """A region of a decoded source placed on the timeline (all values in frames)."""

    source: np.ndarray  # (1 or 2, frames) float32, usually memory-mapped
    start: int
    offset: int
    length: int
    gain: float = 1.0
    fade_in: int = 0  # frames, already including the anti-click micro-fade
    fade_out: int = 0

    @property
    def end(self) -> int:
        return self.start + self.length


@dataclass(frozen=True, slots=True, eq=False)
class PlayTrack:
    """Clips sorted by start, with an index that finds the ones under a block quickly."""

    clips: tuple[PlayClip, ...]
    _starts: list[int] = field(repr=False)
    _max_ends: list[int] = field(repr=False)  # running max of clip ends, in start order
    gain_l: float = 1.0  # volume and pan, already combined
    gain_r: float = 1.0
    meter: int = -1  # slot in MixSnapshot.peaks (the track's row), -1 for none
    fx: FxChain | None = None  # pedals, before the fader (processed every block: tails)

    @classmethod
    def of(
        cls,
        clips: list[PlayClip] | tuple[PlayClip, ...],
        gain_l: float = 1.0,
        gain_r: float = 1.0,
        meter: int = -1,
        fx: FxChain | None = None,
    ) -> PlayTrack:
        ordered = tuple(sorted(clips, key=lambda c: c.start))
        return cls(
            ordered,
            [c.start for c in ordered],
            list(accumulate((c.end for c in ordered), max)),
            gain_l,
            gain_r,
            meter,
            fx,
        )

    def clips_between(self, a: int, b: int) -> range:
        """Indexes of the clips that may overlap ``[a, b)``; a small, ordered window."""
        return range(bisect_right(self._max_ends, a), bisect_left(self._starts, b))

    @property
    def end(self) -> int:
        return self._max_ends[-1] if self._max_ends else 0


@dataclass(frozen=True, slots=True, eq=False)
class MixSnapshot:
    tracks: tuple[PlayTrack, ...] = ()
    limiter: bool = False
    tail: int = 0  # frames the effects keep ringing after the last clip
    # Written by the audio thread: max |sample| per track row since the UI last read it,
    # master in the last slot. Empty when nobody is looking (tests, exports).
    peaks: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float32))

    @property
    def length(self) -> int:
        return max((t.end for t in self.tracks), default=0) + (self.tail if self.tracks else 0)


def safety_limiter() -> Pedalboard:
    """Transparent below the ceiling (bit-exact), never above it. ``pedalboard.Limiter`` isn't
    used: it adds ~4.7 dB of make-up gain and compresses everything above -10 dB."""
    return Pedalboard(
        [
            Compressor(threshold_db=CEILING_DB, ratio=20.0, attack_ms=0.5, release_ms=100.0),
            Clipping(threshold_db=CEILING_DB),
        ]
    )


class Mixer:
    def __init__(self, max_frames: int, rate: int = 48000) -> None:
        self.rate = rate
        self._limiter = safety_limiter()
        self._alloc(max_frames)

    def _alloc(self, max_frames: int) -> None:
        self.max_frames = max_frames
        self._track = np.zeros((CHANNELS, max_frames), np.float32)
        self._master = np.zeros((CHANNELS, max_frames), np.float32)
        self._scaled = np.zeros((CHANNELS, max_frames), np.float32)  # a clip times its envelope
        self._env = np.zeros(max_frames, np.float32)
        self._curve = np.zeros(max_frames, np.float32)
        self._index = np.arange(max_frames, dtype=np.float32)

    def render(self, snapshot: MixSnapshot, pos: int, frames: int) -> np.ndarray:
        """Mixes ``[pos, pos + frames)``; returns a view of the master buffer."""
        if frames > self.max_frames:  # only if the device changed its block size
            self._alloc(frames)
        master = self._master[:, :frames]
        master.fill(0.0)
        end = pos + frames
        for track in snapshot.tracks:
            buf = self._track[:, :frames]
            buf.fill(0.0)
            touched = False
            for i in track.clips_between(pos, end):
                clip = track.clips[i]
                a, b = max(pos, clip.start), min(end, clip.end)
                if a >= b:
                    continue
                src = clip.source[:, clip.offset + a - clip.start : clip.offset + b - clip.start]
                dst = buf[:, a - pos : b - pos]
                env = self._envelope(clip, a - clip.start, b - a)
                if env is None:
                    np.add(dst, src, out=dst)  # mono broadcasts
                else:
                    scaled = self._scaled[: src.shape[0], : b - a]
                    np.multiply(src, env, out=scaled)
                    np.add(dst, scaled, out=dst)
                touched = True
            if track.fx is not None:
                buf[:] = track.fx.process(buf)
                touched = True
            if touched:
                buf[0] *= track.gain_l
                buf[1] *= track.gain_r
                np.add(master, buf, out=master)
                if 0 <= track.meter < len(snapshot.peaks):
                    _raise_peak(snapshot.peaks, track.meter, buf)
        if snapshot.limiter:
            # pedalboard returns a new array (small, and it releases the GIL while working)
            master[:] = self._limiter(master, self.rate, buffer_size=frames, reset=False)
        if len(snapshot.peaks):
            _raise_peak(snapshot.peaks, -1, master)
        return master

    def _envelope(self, clip: PlayClip, rel: int, n: int) -> np.ndarray | None:
        """Gain x fades for in-clip frames ``[rel, rel + n)``; ``None`` when it is all 1."""
        fade_out_at = clip.length - clip.fade_out
        in_fade_in = rel < clip.fade_in
        in_fade_out = rel + n > fade_out_at
        if not (in_fade_in or in_fade_out) and clip.gain == 1.0:
            return None
        env = self._env[:n]
        env.fill(clip.gain)
        if in_fade_in:
            k = min(n, clip.fade_in - rel)
            # sin(((p + 0.5) / fade_in) * pi/2) for p = rel .. rel + k - 1
            done = np.add(self._index[:k], rel + 0.5, out=self._curve[:k])
            self._shape(env[:k], done, clip.fade_in)
        if in_fade_out:
            j = max(0, fade_out_at - rel)
            k = n - j
            # sin(((length - p - 0.5) / fade_out) * pi/2) for p = rel + j .. rel + n - 1
            left = np.subtract(clip.length - rel - j - 0.5, self._index[:k], out=self._curve[:k])
            self._shape(env[j:], left, clip.fade_out)
        return env

    @staticmethod
    def _shape(env: np.ndarray, x: np.ndarray, fade: int) -> None:
        np.multiply(x, HALF_PI / fade, out=x)
        np.sin(x, out=x)
        np.multiply(env, x, out=env)


def _raise_peak(peaks: np.ndarray, slot: int, buf: np.ndarray) -> None:
    peak = max(float(buf.max()), -float(buf.min()))  # reductions: no temporary array
    if peak > peaks[slot]:
        peaks[slot] = peak
