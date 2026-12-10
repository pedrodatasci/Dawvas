"""Windows installer: Inno Setup 6 compiles ``scripts/installer/dawvas.iss`` around
``dist/Dawvas`` (Start menu entry, optional desktop icon, ``.dawvas`` association,
uninstaller; per-user by default, no admin)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def find_iscc() -> str | None:
    found = shutil.which("iscc")
    if found:
        return found
    programs = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES")]
    programs.append(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"))
    for base in filter(None, programs):
        candidate = Path(base) / "Inno Setup 6" / "ISCC.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def installer(root: Path, dist: Path, version: str) -> list[Path]:
    iscc = find_iscc()
    if iscc is None:
        print(
            "Inno Setup 6 não encontrado: o instalador não foi gerado (instale de"
            " https://jrsoftware.org/isdl.php ou: winget install JRSoftware.InnoSetup)"
        )
        return []
    subprocess.run(
        [
            iscc,
            "/Q",
            f"/DAppVersion={version}",
            f"/DSourceDir={dist / 'Dawvas'}",
            f"/DOutputDir={dist}",
            f"/DIconFile={root / 'src' / 'dawvas' / 'assets' / 'icon.ico'}",
            f"/DLicenseFile={root / 'LICENSE'}",
            str(root / "scripts" / "installer" / "dawvas.iss"),
        ],
        check=True,
    )
    return [dist / f"Dawvas-{version}-windows-setup.exe"]
