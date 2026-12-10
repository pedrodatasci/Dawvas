"""Clip menu commands: rename, color, normalize and reverse (one undo step each).

Reverse doesn't rewrite anything: the UI writes the reversed audio to a new file and the
clip moves to it (``reverse_clip``); undo moves it back.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from dawvas.model.edit import CLIP_GAIN_DB
from dawvas.model.project import Clip, Project

NORMALIZE_DB = -1.0  # the peak lands here: the master limiter's ceiling


@dataclass(eq=False)
class SetClipFields:
    changes: list[tuple[Clip, dict[str, Any], dict[str, Any]]]  # clip, old, new
    text: str

    def redo(self, project: Project) -> None:
        for clip, _, new in self.changes:
            for name, value in new.items():
                setattr(clip, name, value)

    def undo(self, project: Project) -> None:
        for clip, old, _ in self.changes:
            for name, value in old.items():
                setattr(clip, name, value)


def set_fields(clips: list[Clip], text: str, **values: Any) -> SetClipFields | None:
    """``None`` if nothing would change."""
    changes = []
    for clip in clips:
        old = {k: getattr(clip, k) for k in values}
        if old != values:
            changes.append((clip, old, dict(values)))
    return SetClipFields(changes, text) if changes else None


def rename_clips(clips: list[Clip], name: str) -> SetClipFields | None:
    return set_fields(clips, "Renomear clipe", name=name.strip())


def color_clips(clips: list[Clip], color: str) -> SetClipFields | None:
    return set_fields(clips, "Cor do clipe", color=color)


def normalize_gain(peak: float) -> float:
    """The clip gain that brings ``peak`` (at gain 1) to NORMALIZE_DB, within the clip range."""
    if peak <= 0.0:
        return 1.0
    db = NORMALIZE_DB - 20 * math.log10(peak)
    db = min(max(db, CLIP_GAIN_DB[0]), CLIP_GAIN_DB[1])
    return 10 ** (db / 20)


def normalize_clips(peaks: dict[Clip, float]) -> SetClipFields | None:
    """Each clip on its own (the loud take doesn't hold back the quiet one)."""
    changes = []
    for clip, peak in peaks.items():
        gain = normalize_gain(peak)
        if gain != clip.gain:
            changes.append((clip, {"gain": clip.gain}, {"gain": gain}))
    return SetClipFields(changes, "Normalizar") if changes else None


def reverse_clip(clip: Clip, source_id: str) -> SetClipFields:
    """``source_id``: the clip's region, reversed, as a source of its own (offset 0). Gain
    and fades stay where they are on the timeline."""
    return SetClipFields(
        [
            (
                clip,
                {"source_id": clip.source_id, "source_offset": clip.source_offset},
                {"source_id": source_id, "source_offset": 0},
            )
        ],
        "Inverter clipe",
    )
