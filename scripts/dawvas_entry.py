"""What the packaged builds run (``python -m dawvas`` without Python)."""

import ctypes.util
import sys
from pathlib import Path

if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
    # sounddevice asks the system for PortAudio; the build carries its own (scripts/build.py)
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "libportaudio.so.2"
    if bundled.is_file():
        system_lookup = ctypes.util.find_library
        ctypes.util.find_library = lambda name: (
            str(bundled) if name == "portaudio" else system_lookup(name)
        )

from dawvas.__main__ import main

sys.exit(main())
