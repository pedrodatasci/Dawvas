"""AFINADOR: puts each sung note on the notes of a key and scale (offline).

1. the pitch of the mid signal every 5 ms (``pitch.py``);
2. the notes in it, each with its centre (``notes.py``);
3. each note's target: the nearest note of the scale on the band's tuning, or the one set
   by hand in the editor (``n:<frame>`` params, <0 = leave it);
4. one shift per note (CORREÇÃO of the way there; notes within TOLERÂNCIA are left alone),
   changing in the gaps between notes, so vibrato and slides keep their shape: no warble,
   no robot;
5. Rubber Band moves the pitch, formants kept, one fixed shift per note (``shift.py``).

Only for one voice at a time (a separated "Voz" track, not voice and guitar together).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from dawvas.clean import notes as notes_mod
from dawvas.clean import pitch, shift
from dawvas.clean.common import Progress
from dawvas.clean.notes import Note
from dawvas.fx.params import ParamSpec

SCALES = {
    "maior": (0, 2, 4, 5, 7, 9, 11),
    "menor": (0, 2, 3, 5, 7, 8, 10),
    "cromática": tuple(range(12)),
}


@dataclass(frozen=True, slots=True)
class Plan:
    """What the tuner will do to one source: for the editor to draw, and for processing."""

    f0: np.ndarray  # Hz per 5 ms frame, 0 = not sung
    notes: list[Note]
    goals: list[float | None]  # target MIDI per note (None: left alone)
    semis: np.ndarray  # shift per frame (constant along each note)


class VoiceTuner:
    kind = "tuner"
    title = "AFINADOR"
    VERSION = 6  # bump whenever the output changes: it is part of the cache key
    SPECS = (
        ParamSpec("key", "TOM", 0.0, 11.0, 0.0, unit="nota", step=1.0),
        ParamSpec("amount", "CORREÇÃO", 0.0, 1.0, 1.0),
        ParamSpec("tolerance", "TOLERÂNCIA", 0.0, 50.0, 10.0, unit="cents"),
    )
    SWITCH = ("scale", "escala", tuple(SCALES))
    # cents the band is tuned off A = 440 Hz: the notes are theirs, not the tuning fork's
    # ("Detectar tom" measures it on the other tracks)
    EXTRA: ClassVar[dict[str, float]] = {"ref": 0.0}

    @classmethod
    def for_source(cls, params: Mapping[str, float], source_id: str) -> dict[str, float]:
        """The params one source is processed with: its own notes' targets only
        (``n:<source>:<frame>`` in the slot becomes ``n:<frame>``)."""
        mine = f"n:{source_id}:"
        out = {k: v for k, v in params.items() if not k.startswith("n:")}
        out.update({"n:" + k[len(mine) :]: v for k, v in params.items() if k.startswith(mine)})
        return out

    @classmethod
    def analyse(cls, audio: np.ndarray, rate: int) -> tuple[np.ndarray, list[Note]]:
        """The slow part, which only depends on the audio: pitch and notes."""
        f0 = pitch.track(np.asarray(audio, np.float32).mean(axis=0), rate)
        return f0, notes_mod.find_notes(f0)

    @classmethod
    def plan(cls, f0: np.ndarray, notes: list[Note], params: Mapping[str, float]) -> Plan:
        values = {s.name: s.clamp(params.get(s.name, s.default)) for s in cls.SPECS}
        scale = tuple(SCALES)[int(params.get("scale", 0.0)) % len(SCALES)]
        reference = min(max(params.get("ref", 0.0), -50.0), 50.0) / 100
        scale_notes = [(round(values["key"]) + step) % 12 for step in SCALES[scale]]
        overrides = {int(k[2:]): v for k, v in params.items() if k.startswith("n:")}
        goals = notes_mod.targets(notes, scale_notes, reference, overrides)
        semis = notes_mod.steps(f0, notes, goals, values["amount"], values["tolerance"])
        return Plan(f0, notes, goals, semis)

    @classmethod
    def process(
        cls, audio: np.ndarray, rate: int, params: dict[str, float], progress: Progress
    ) -> np.ndarray:
        """``audio`` (channels, frames) -> tuned copy, same shape, float32."""
        audio = np.asarray(audio, np.float32)
        if params.get("amount", 1.0) <= 0.0:
            return audio.copy()
        f0, found = cls.analyse(audio, rate)
        progress(0.3)
        plan = cls.plan(f0, found, params)
        if not np.any(plan.semis):
            return audio.copy()
        # each sample takes its frame's step (nearest frame: no ramps between frames)
        times = pitch.frame_times(len(f0))
        frame = np.rint(np.interp(np.arange(audio.shape[1]) / rate, times, np.arange(len(f0))))
        per_sample = plan.semis[frame.astype(np.int64)]
        return shift.shift(audio, rate, per_sample, lambda x: progress(0.3 + 0.7 * x))
