"""Windows installer: Inno Setup 6 compiles ``scripts/installer/dawvas.iss`` around
``dist/Dawvas`` (Start menu entry, optional desktop icon, ``.dawvas`` association,
uninstaller; per-user by default, no admin). Also a portable zip: the same folder, nothing to
install (its name has no version, so a link to the latest release's copy never changes)."""

from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from pathlib import Path

PORTABLE = "Dawvas-windows-portatil.zip"
README = """Dawvas {version} (versão portátil para Windows 10/11, 64 bits)

COMO ABRIR
1. Se você está vendo este arquivo dentro do zip, ainda não extraiu: feche, clique com o
   botão direito no .zip e escolha "Extrair tudo...". O Dawvas não abre de dentro do zip.
2. Na pasta extraída, entre na pasta "Dawvas" e dê dois cliques em "Dawvas.exe".
3. Se aparecer "O Windows protegeu o computador", clique em "Mais informações" e depois em
   "Executar assim mesmo" (aparece porque o Dawvas não tem uma assinatura paga).

Não precisa instalar nada, nem Python. Para levar para outro computador, copie a pasta
"Dawvas" inteira (o Dawvas.exe sozinho não funciona: ele precisa da pasta _internal ao lado).
Para remover, apague a pasta. Seus projetos e configurações ficam em C:\\Users\\<você>\\.dawvas

Mais informações: https://github.com/pedrodatasci/Dawvas
"""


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


def portable(dist: Path, version: str) -> list[Path]:
    """``Dawvas/`` (the app folder) and ``Dawvas/LEIA-ME.txt`` in one zip."""
    app, out = dist / "Dawvas", dist / PORTABLE
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(app.rglob("*")):
            if path.is_file():
                z.write(path, Path("Dawvas") / path.relative_to(app))
        text = README.format(version=version).replace("\n", "\r\n")  # Notepad-friendly
        z.writestr("Dawvas/LEIA-ME.txt", text.encode("utf-8-sig"))
    return [out]
