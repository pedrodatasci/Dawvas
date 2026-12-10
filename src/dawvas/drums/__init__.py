"""Drums inferred from a guitar take played without a click (BATERIA).

``onsets.py`` finds the attacks and the tempo, ``grid.py`` the beats (following a tempo that
drifts) and the "1" of each bar, ``kit.py`` plays a simple pattern on them with synthesized
pieces, one file per piece so each gets its own track to mix.
"""

from pathlib import Path

VERSION = 1  # bump when the analysis or the sounds change: part of the folder key

# (track name, file name), in the order the tracks are added
PIECES = (
    ("Bumbo", "bumbo.flac"),
    ("Caixa", "caixa.flac"),
    ("Chimbal", "chimbal.flac"),
    ("Prato", "prato.flac"),
)
ANALYSIS = "grade.json"  # the beats found, next to the variants made from them

TEMPOS = (-1, 0, 1)  # half, as found, double


def drums_dir() -> Path:
    """Results live here, not in the cache: projects point at these files."""
    return Path.home() / ".dawvas" / "drums"


def variant_name(tempo: int, shift: int) -> str:
    """The folder of one take on the grid: tempo -1/0/1 and the "1" moved by 0-3 beats."""
    return f"t{tempo:+d}s{shift}"


def parse_variant(name: str) -> tuple[int, int] | None:
    """The (tempo, shift) of a folder made by :func:`variant_name`, else None."""
    tempo_part, _, shift_part = name.removeprefix("t").partition("s")
    try:
        tempo, shift = int(tempo_part), int(shift_part)
    except ValueError:
        return None
    if tempo not in TEMPOS or not 0 <= shift < 4 or name != variant_name(tempo, shift):
        return None
    return tempo, shift
