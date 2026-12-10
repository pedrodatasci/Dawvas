"""Stands in for dawvas.stems.worker in the UI tests (same arguments, same output files):
each stem is half the input. FAKE_STEMS=fail exits with an error, FAKE_STEMS=hang never ends."""

import os
import sys
import time
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

from dawvas.stems import STEM_FILES


def main(argv: list[str]) -> int:
    source, offset, length, out, _models = argv
    mode = os.environ.get("FAKE_STEMS", "")
    print("separate 0.500", flush=True)
    if mode == "fail":
        print("RuntimeError: modelo quebrado", file=sys.stderr, flush=True)
        return 1
    if mode == "hang":
        time.sleep(60)
    audio = np.load(source, mmap_mode="r")[:, int(offset) : int(offset) + int(length)]
    out = Path(out)
    out.mkdir(parents=True)
    for name in STEM_FILES:
        with AudioFile(str(out / name), "w", 48000, audio.shape[0], bit_depth=24) as f:
            f.write(np.asarray(audio, np.float32) * 0.5)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
