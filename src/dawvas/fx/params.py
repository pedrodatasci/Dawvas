"""Effect parameters: the UI writes a target, the audio thread glides to it once per block.

The glide is one pole per block (time constant TAU, whatever the block size) and, inside the
block, a straight ramp from the old value to the new one, so turning a knob never steps.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

NOTE_NAMES = ("Dó", "Dó#", "Ré", "Ré#", "Mi", "Fá", "Fá#", "Sol", "Sol#", "Lá", "Lá#", "Si")
TAU = 0.03  # seconds to get ~63% of the way to a new target


@dataclass(frozen=True, slots=True)
class ParamSpec:
    name: str  # key in FxSlot.params
    label: str  # written on the pedal (pt-BR)
    minimum: float
    maximum: float
    default: float
    curve: str = "lin"  # "lin" or "log" (how the knob sweeps it)
    unit: str = ""  # "nota": the value is a note, 0 = Dó
    step: float = 0.0  # > 0: the knob clicks into multiples of it (a note, a choice)
    choices: tuple[str, ...] = ()  # a selector knob: the value is the index of one of these

    def clamp(self, value: float) -> float:
        return min(max(float(value), self.minimum), self.maximum)

    def to_norm(self, value: float) -> float:
        """Knob position 0..1 for ``value``."""
        value = self.clamp(value)
        if self.curve == "log":
            return math.log(value / self.minimum) / math.log(self.maximum / self.minimum)
        return (value - self.minimum) / (self.maximum - self.minimum)

    def from_norm(self, norm: float) -> float:
        norm = min(max(norm, 0.0), 1.0)
        if self.curve == "log":
            return self.minimum * (self.maximum / self.minimum) ** norm
        value = self.minimum + norm * (self.maximum - self.minimum)
        return round(value / self.step) * self.step if self.step else value

    def text(self, value: float) -> str:
        if self.choices:
            return self.choices[min(max(round(value), 0), len(self.choices) - 1)]
        if self.unit == "nota":
            return NOTE_NAMES[round(value) % 12]
        if self.unit == "Hz":
            return f"{value / 1000:.1f} kHz" if value >= 1000 else f"{value:.0f} Hz"
        if self.unit:
            return f"{value:.0f} {self.unit}" if abs(value) >= 10 else f"{value:.1f} {self.unit}"
        return f"{value * 10:.1f}"  # plain 0..1 knobs read 0..10, like on a pedal


class Param:
    def __init__(self, spec: ParamSpec) -> None:
        self.spec = spec
        self.target = spec.default  # written by the UI thread
        self.value = spec.default  # owned by the audio thread

    def set(self, value: float, immediate: bool = False) -> None:
        self.target = self.spec.clamp(value)
        if immediate:
            self.value = self.target

    def step(self, frames: int, rate: int) -> tuple[float, float]:
        """(value at the start, value at the end) of a block of ``frames``."""
        start, target = self.value, self.target
        if start != target:
            new = start + (target - start) * (1.0 - math.exp(-frames / (rate * TAU)))
            span = self.spec.maximum - self.spec.minimum
            self.value = target if abs(target - new) < 1e-4 * span else new
        return start, self.value


def ramp(start: float, end: float, frames: int) -> np.ndarray | float:
    """Per-frame values ending exactly on ``end``; a plain float when nothing moves."""
    if start == end:
        return start
    return np.linspace(start, end, frames + 1, dtype=np.float32)[1:]
