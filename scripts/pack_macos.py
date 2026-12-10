"""macOS: finishes ``dist/Dawvas.app`` (version, Retina, ``.dawvas`` documents) and wraps it
in a ``.dmg`` with a shortcut to Applications, to drag it in.

Not signed with an Apple Developer ID (that needs a paid account): the first time, open it
with the right button → Abrir (or System Settings → Privacy & Security → "Open Anyway").
"""

from __future__ import annotations

import plistlib
import shutil
import subprocess
from pathlib import Path

DOCUMENT_UTI = "org.dawvas.projeto"


def finish_app(app: Path, version: str) -> None:
    info = app / "Contents" / "Info.plist"
    with info.open("rb") as f:
        plist = plistlib.load(f)
    plist.update(
        {
            "CFBundleName": "Dawvas",
            "CFBundleDisplayName": "Dawvas",
            "CFBundleShortVersionString": version,
            "CFBundleVersion": version,
            "NSHighResolutionCapable": True,
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "Projeto do Dawvas",
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Owner",
                    "LSItemContentTypes": [DOCUMENT_UTI],
                }
            ],
            "UTExportedTypeDeclarations": [
                {
                    "UTTypeIdentifier": DOCUMENT_UTI,
                    "UTTypeDescription": "Projeto do Dawvas",
                    "UTTypeConformsTo": ["public.json", "public.data"],
                    "UTTypeTagSpecification": {"public.filename-extension": ["dawvas"]},
                }
            ],
        }
    )
    with info.open("wb") as f:
        plistlib.dump(plist, f)
    # the Info.plist is part of the signature: sign again (ad hoc, as PyInstaller did)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)


def dmg(root: Path, dist: Path, version: str) -> list[Path]:
    app = dist / "Dawvas.app"
    finish_app(app, version)
    stage = root / "build" / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    shutil.copytree(app, stage / "Dawvas.app", symlinks=True)
    (stage / "Applications").symlink_to("/Applications")
    out = dist / f"Dawvas-{version}-macos.dmg"
    out.unlink(missing_ok=True)
    subprocess.run(
        ["hdiutil", "create", "-volname", "Dawvas", "-srcfolder", str(stage), "-ov",
         "-format", "UDZO", str(out)],
        check=True,
    )  # fmt: skip
    return [out]
