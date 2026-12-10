"""Stem separation (voice x instrument) with ``audio-separator`` (optional: ``dawvas[stems]``).

The heavy work runs in ``worker.py``, in its own process; nothing here imports the package.
"""

from pathlib import Path

# Mel-Band Roformer (torch, CPU): slow (~8x the clip's length) but it really pulls a guitar
# out of a voice recorded with one mic; the MDX-Net models left it in (docs/ROADMAP.md M8)
MODEL = "vocals_mel_band_roformer.ckpt"
MODEL_MB = 915  # the download, told to the user the first time
STEM_FILES = ("voz.flac", "instrumento.flac")  # in model.commands.STEM_TRACKS order


def models_dir() -> Path:
    return Path.home() / ".dawvas" / "models"


def stems_dir() -> Path:
    """Results live here, not in the cache: projects point at these files."""
    return Path.home() / ".dawvas" / "stems"
