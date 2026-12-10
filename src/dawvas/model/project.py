"""Project state: plain data, no Qt and no audio. All edits go through model.commands."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

PROJECT_RATE = 48000


@dataclass(slots=True, eq=False)
class Source:
    """An imported file. ``frames`` is 0 until it has been decoded."""

    id: str
    path: str
    frames: int = 0

    @property
    def name(self) -> str:
        return Path(self.path).name


@dataclass(slots=True, eq=False)
class Clip:
    """A non-destructive region of a source placed on the timeline (frames everywhere)."""

    source_id: str
    start: int
    length: int = 0  # 0 while the source is still decoding
    source_offset: int = 0
    gain: float = 1.0
    fade_in: int = 0
    fade_out: int = 0
    name: str = ""  # shown on the clip; empty: the file name
    color: str = ""  # a CLIP_COLORS key of the UI; empty: the default

    @property
    def end(self) -> int:
        return self.start + self.length


@dataclass(slots=True, eq=False)
class FxSlot:
    kind: str
    params: dict[str, float] = field(default_factory=dict)
    bypass: bool = False


@dataclass(slots=True, eq=False)
class Frozen:
    """What a frozen track really is, kept aside while it plays one rendered clip."""

    clips: list[Clip]
    fx: list[FxSlot]


@dataclass(slots=True, eq=False)
class Track:
    name: str
    clips: list[Clip] = field(default_factory=list)
    volume_db: float = 0.0
    pan: float = 0.0  # -1 (left) .. +1 (right)
    mute: bool = False
    solo: bool = False
    fx: list[FxSlot] = field(default_factory=list)
    frozen: Frozen | None = None  # set: clips is the render of these clips through these fx


@dataclass(slots=True, eq=False)
class Project:
    rate: int = PROJECT_RATE
    bpm: float = 120.0
    beats_per_bar: int = 4
    master_limiter: bool = True  # safety ceiling at -1 dBFS on the master
    markers: list[int] = field(default_factory=list)  # frames on the ruler, sorted
    sources: dict[str, Source] = field(default_factory=dict)
    tracks: list[Track] = field(default_factory=list)

    def add_source(self, path: str) -> Source:
        """Registers a file, reusing the existing source if it was imported before."""
        for source in self.sources.values():
            if source.path == path:
                return source
        source = Source(f"s{len(self.sources) + 1}", path)
        self.sources[source.id] = source
        return source

    def track_of(self, clip: Clip) -> Track | None:
        return next((t for t in self.tracks if any(c is clip for c in t.clips)), None)

    @property
    def length(self) -> int:
        return max((c.end for t in self.tracks for c in t.clips), default=0)
