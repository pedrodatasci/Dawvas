"""Model -> immutable MixSnapshot the engine plays (rebuilt after every edit)."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping

import numpy as np

from dawvas.audio.mixer import MixSnapshot, PlayClip, PlayTrack
from dawvas.fx.chain import EffectBank
from dawvas.model.project import Clip, Project, Track

MICRO_FADE = 64  # automatic anti-click fade on every clip edge (frames)
MIN_DB = -60.0  # the bottom of the volume fader means silence
MAX_DB = 6.0


def db_to_gain(db: float) -> float:
    return 0.0 if db <= MIN_DB else 10.0 ** (db / 20.0)


def pan_gains(pan: float, gain: float = 1.0) -> tuple[float, float]:
    """Constant-power pan law: -3 dB per side in the center."""
    theta = (min(max(pan, -1.0), 1.0) + 1.0) * math.pi / 4.0
    return gain * math.cos(theta), gain * math.sin(theta)


def _seamless(a: Clip, b: Clip) -> bool:
    """``b`` continues ``a`` exactly (e.g. a cut that was not moved): no click to hide there."""
    return (
        a.end == b.start
        and a.source_id == b.source_id
        and a.source_offset + a.length == b.source_offset
        and a.gain == b.gain
        and a.fade_out == 0
        and b.fade_in == 0
    )


def _play_clips(track: Track, sources: Mapping[str, np.ndarray]) -> list[PlayClip]:
    clips = sorted(
        (c for c in track.clips if c.length > 0 and c.source_id in sources),
        key=lambda c: c.start,
    )
    out = []
    for i, c in enumerate(clips):
        source = sources[c.source_id]
        length = min(c.length, source.shape[1] - c.source_offset)  # relinked to a shorter file
        if length <= 0:
            continue
        joined_left = i > 0 and _seamless(clips[i - 1], c)
        joined_right = i + 1 < len(clips) and _seamless(c, clips[i + 1])
        fade_in = c.fade_in if joined_left else max(c.fade_in, MICRO_FADE)
        fade_out = c.fade_out if joined_right else max(c.fade_out, MICRO_FADE)
        out.append(
            PlayClip(
                source,
                c.start,
                c.source_offset,
                length,
                c.gain,
                min(fade_in, length),
                min(fade_out, length),
            )
        )
    return out


def build_snapshot(
    project: Project,
    sources: Mapping[str, np.ndarray],
    bank: EffectBank | None = None,
    only: Track | None = None,
    track_sources: Callable[[Track], Mapping[str, np.ndarray]] | None = None,
) -> MixSnapshot:
    """Only decoded clips of audible tracks (mute wins; any solo silences the rest).

    ``bank`` provides the tracks' pedals (none without it). With ``only`` (a stem): just that
    track, ignoring mute/solo, without the master limiter. ``track_sources`` gives a track
    other audio for its sources (the cleaned copies of a LIMPA VOZ).
    """
    any_solo = any(t.solo for t in project.tracks)
    tracks, tail = [], 0.0
    for row, track in enumerate(project.tracks):
        if only is not None and track is not only:
            continue
        if only is None and (track.mute or (any_solo and not track.solo)):
            continue
        clips = _play_clips(track, track_sources(track) if track_sources else sources)
        gain_l, gain_r = pan_gains(track.pan, db_to_gain(track.volume_db))
        if clips and (gain_l or gain_r):
            chain = bank.chain(track, project.bpm) if bank is not None else None
            tail = max(tail, chain.tail_seconds if chain else 0.0)
            tracks.append(PlayTrack.of(clips, gain_l, gain_r, meter=row, fx=chain))
    return MixSnapshot(
        tuple(tracks),
        limiter=project.master_limiter and only is None,
        tail=int(tail * project.rate),
        peaks=np.zeros(len(project.tracks) + 1, np.float32),
    )


def track_snapshot(
    project: Project,
    track: Track,
    sources: Mapping[str, np.ndarray],
    bank: EffectBank,
    track_sources: Callable[[Track], Mapping[str, np.ndarray]] | None = None,
) -> MixSnapshot:
    """One track through its pedals, before its fader (no volume, pan or limiter): what a
    freeze renders, so the frozen clip plays back through the fader exactly as before."""
    clips = _play_clips(track, track_sources(track) if track_sources else sources)
    chain = bank.chain(track, project.bpm)
    tail = chain.tail_seconds if chain else 0.0
    return MixSnapshot(
        (PlayTrack.of(clips, 1.0, 1.0, -1, chain),) if clips else (),
        limiter=False,
        tail=int(tail * project.rate),
        peaks=np.zeros(1, np.float32),
    )
