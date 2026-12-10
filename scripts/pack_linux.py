"""Linux: a ``.deb`` (installs to /opt/dawvas, menu entry, icon, ``.dawvas`` type) and an
AppImage (one file that runs anywhere, nothing to install). Both carry their own PortAudio.

Built on an old distro, it runs on newer ones (glibc only moves forward): the release build
uses Ubuntu 22.04.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

LIB_DIRS = ("/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/usr/lib", "/lib/x86_64-linux-gnu")


def portaudio() -> Path:
    """The system's libportaudio.so.2 (``apt install libportaudio2``), bundled in the app."""
    extra = os.environ.get("LD_LIBRARY_PATH", "").split(":")
    for folder in (*filter(None, extra), *LIB_DIRS):
        candidate = Path(folder) / "libportaudio.so.2"
        if candidate.is_file():
            return candidate.resolve()
    raise SystemExit(
        "libportaudio.so.2 não encontrada: instale com  sudo apt install libportaudio2"
    )


def _copy(src: Path, dst: Path) -> None:
    """Data files are 0644 whatever the source says (a checkout on a Windows drive: 0777)."""
    shutil.copyfile(src, dst)
    dst.chmod(0o644)


def _desktop(root: Path, exec_: str) -> str:
    text = (root / "scripts" / "installer" / "dawvas.desktop").read_text(encoding="utf-8")
    return text.replace("@EXEC@", exec_)


def deb(root: Path, dist: Path, version: str) -> list[Path]:
    if shutil.which("dpkg-deb") is None:
        print("dpkg-deb não encontrado: o .deb não foi gerado")
        return []
    tree = root / "build" / "deb" / "dawvas"
    shutil.rmtree(tree, ignore_errors=True)
    shutil.copytree(dist / "Dawvas", tree / "opt" / "dawvas", symlinks=True)
    (tree / "usr" / "bin").mkdir(parents=True)
    (tree / "usr" / "bin" / "dawvas").symlink_to("/opt/dawvas/Dawvas")
    share = tree / "usr" / "share"
    (share / "applications").mkdir(parents=True)
    (share / "applications" / "dawvas.desktop").write_text(_desktop(root, "dawvas"), "utf-8")
    icons = share / "icons" / "hicolor" / "256x256" / "apps"
    icons.mkdir(parents=True)
    _copy(root / "src" / "dawvas" / "assets" / "icon.png", icons / "dawvas.png")
    (share / "mime" / "packages").mkdir(parents=True)
    _copy(root / "scripts" / "installer" / "dawvas-mime.xml",
                share / "mime" / "packages" / "dawvas.xml")  # fmt: skip
    (share / "doc" / "dawvas").mkdir(parents=True)
    _copy(root / "LICENSE", share / "doc" / "dawvas" / "copyright")
    size_kb = sum(f.stat().st_size for f in tree.rglob("*") if f.is_file()) // 1024
    (tree / "DEBIAN").mkdir()
    (tree / "DEBIAN" / "control").write_text(
        "Package: dawvas\n"
        f"Version: {version}\n"
        "Architecture: amd64\n"
        f"Maintainer: {os.environ.get('DAWVAS_MAINTAINER', 'Dawvas')}\n"
        f"Installed-Size: {size_kb}\n"
        "Depends: libc6 (>= 2.35)\n"
        "Section: sound\n"
        "Priority: optional\n"
        "Description: DAW simples e leve, com visual tosco de Paint\n"
        " Importa áudio e vídeo, corta e arruma clips, pedais por faixa, limpeza de voz\n"
        " e violão, afinador de voz, bateria que segue o violão e exportação.\n",
        "utf-8",
    )
    out = dist / f"dawvas_{version}_amd64.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(tree), str(out)], check=True)
    return [out]


def appimage(root: Path, dist: Path, version: str) -> list[Path]:
    tool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool")
    if tool is None:
        print("appimagetool não encontrado: o AppImage não foi gerado (defina APPIMAGETOOL)")
        return []
    appdir = root / "build" / "Dawvas.AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    shutil.copytree(dist / "Dawvas", appdir, symlinks=True)
    run = appdir / "AppRun"
    run.write_text('#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\n'
                   'exec "$HERE/Dawvas" "$@"\n', "utf-8")  # fmt: skip
    run.chmod(0o755)
    (appdir / "dawvas.desktop").write_text(_desktop(root, "Dawvas"), "utf-8")
    _copy(root / "src" / "dawvas" / "assets" / "icon.png", appdir / "dawvas.png")
    _copy(appdir / "dawvas.png", appdir / ".DirIcon")
    out = dist / f"Dawvas-{version}-x86_64.AppImage"
    env = {**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"}  # no FUSE needed
    subprocess.run([tool, "--no-appstream", str(appdir), str(out)], check=True, env=env)
    return [out]
