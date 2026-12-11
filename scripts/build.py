"""Packaged Dawvas for the system this runs on (PyInstaller can't build for another one):
the app, no Python needed and no terminal window, plus its installer.

    pip install -e ".[build]"
    python scripts/build.py                  # app + installer
    python scripts/build.py --no-installer   # just the app

In ``dist/``:
  Windows  Dawvas/Dawvas.exe       Dawvas-<v>-windows-setup.exe   (needs Inno Setup 6)
  macOS    Dawvas.app              Dawvas-<v>-macos.dmg
  Linux    Dawvas/Dawvas           dawvas_<v>_amd64.deb and Dawvas-<v>-x86_64.AppImage
                                   (the AppImage needs appimagetool)

The stem splitter stays out (torch and its model are several GB): it keeps working when
Dawvas runs from Python with ``.[stems]``.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import PyInstaller.__main__

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the pack_* modules next to this

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
ASSETS = ROOT / "src" / "dawvas" / "assets"
LEFT_OUT = [  # optional (stems) or development only: pulled in by nothing the app runs
    "torch", "torchaudio", "audio_separator", "onnxruntime", "librosa", "numba",
    "matplotlib", "tkinter", "pytest", "IPython",
]  # fmt: skip


def version() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from dawvas import __version__

    return __version__


def platform_args() -> list[str]:
    if sys.platform == "win32":
        return [f"--icon={ASSETS / 'icon.ico'}"]
    if sys.platform == "darwin":
        return [f"--icon={ASSETS / 'icon.png'}", "--osx-bundle-identifier=org.dawvas.Dawvas"]
    from pack_linux import portaudio

    return [f"--add-binary={portaudio()}:."]  # sounddevice wants the system's (dawvas_entry.py)


def build_app() -> None:
    for old in (DIST / "Dawvas", DIST / "Dawvas.app"):
        shutil.rmtree(old, ignore_errors=True)
    PyInstaller.__main__.run(
        [
            str(ROOT / "scripts" / "dawvas_entry.py"),
            "--noconfirm",
            "--clean",
            "--name=Dawvas",
            "--windowed",  # no terminal window (and a .app on macOS)
            "--collect-data=dawvas",  # fonts, icon, skins
            "--collect-data=imageio_ffmpeg",  # its ffmpeg (m4a, aac, video...)
            "--collect-all=pedalboard",
            f"--distpath={DIST}",
            f"--workpath={ROOT / 'build' / 'pyinstaller'}",
            f"--specpath={ROOT / 'build'}",
            *platform_args(),
            *(f"--exclude-module={name}" for name in LEFT_OUT),
        ]
    )


def build_installer(v: str) -> list[Path]:
    if sys.platform == "win32":
        from pack_windows import installer, portable

        return [*installer(ROOT, DIST, v), *portable(DIST, v)]
    if sys.platform == "darwin":
        from pack_macos import dmg

        return dmg(ROOT, DIST, v)
    from pack_linux import appimage, deb

    return [*deb(ROOT, DIST, v), *appimage(ROOT, DIST, v)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-installer", action="store_true", help="só o app, sem instalador")
    args = parser.parse_args()
    v = version()
    build_app()
    made = [] if args.no_installer else build_installer(v)
    print(f"\nDawvas {v} pronto em {DIST}:")
    for path in made:
        print(f"  {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
