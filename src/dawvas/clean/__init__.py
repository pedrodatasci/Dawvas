"""Offline pedals: they process a track's audio files in the background (cleaners, and the
tuner after them).

They sit first in the chain (before the clip gains and the live pedals) and the track plays
the processed copy, so they cost nothing while playing.
"""

from dawvas.clean.guitar import GuitarClean
from dawvas.clean.tuner import VoiceTuner
from dawvas.clean.voice import VoiceClean

CLEANERS = {c.kind: c for c in (VoiceClean, GuitarClean, VoiceTuner)}
