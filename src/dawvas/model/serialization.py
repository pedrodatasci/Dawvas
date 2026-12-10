""".dawvas files: the project as JSON, with a format version.

Each source keeps its path relative to the project file (so a folder can be moved or copied
as a whole) and its absolute path (so the project file alone can be moved). Opening tries
the relative one first. ``ui`` is an opaque dict for view state (loop, zoom...) that the
model doesn't interpret.
"""

from __future__ import annotations

import json
import os
from dataclasses import fields
from pathlib import Path
from typing import Any

from dawvas.model.project import Clip, Frozen, FxSlot, Project, Source, Track

FORMAT = "dawvas"
VERSION = 2  # 2: frozen tracks (an older Dawvas would drop their real clips)


class ProjectFileError(Exception):
    pass


def _relative(path: str, folder: Path) -> str | None:
    try:
        return Path(os.path.relpath(path, folder)).as_posix()
    except ValueError:  # another drive on Windows
        return None


def to_dict(project: Project, folder: Path, ui: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "version": VERSION,
        "rate": project.rate,
        "bpm": project.bpm,
        "beats_per_bar": project.beats_per_bar,
        "master_limiter": project.master_limiter,
        "markers": project.markers,
        "sources": [
            {"id": s.id, "path": s.path, "relative": _relative(s.path, folder), "frames": s.frames}
            for s in project.sources.values()
        ],
        "tracks": [
            {
                "name": t.name,
                "volume_db": t.volume_db,
                "pan": t.pan,
                "mute": t.mute,
                "solo": t.solo,
                "fx": _fx_out(t.fx),
                "clips": _clips_out(t.clips),
                "frozen": None
                if t.frozen is None
                else {"clips": _clips_out(t.frozen.clips), "fx": _fx_out(t.frozen.fx)},
            }
            for t in project.tracks
        ],
        "ui": ui or {},
    }


def from_dict(data: dict[str, Any], folder: Path) -> tuple[Project, dict[str, Any]]:
    if data.get("format") != FORMAT:
        raise ProjectFileError("não é um projeto do Dawvas")
    if data.get("version", 0) > VERSION:
        raise ProjectFileError("projeto feito por uma versão mais nova do Dawvas")
    try:
        project = Project(
            rate=data["rate"],
            bpm=data["bpm"],
            beats_per_bar=data["beats_per_bar"],
            master_limiter=data.get("master_limiter", True),
            markers=sorted(int(m) for m in data.get("markers", [])),
        )
        for s in data["sources"]:
            project.sources[s["id"]] = Source(s["id"], _resolve(s, folder), s["frames"])
        for t in data["tracks"]:
            project.tracks.append(
                Track(
                    t["name"],
                    [Clip(**c) for c in t["clips"]],
                    t["volume_db"],
                    t["pan"],
                    t["mute"],
                    t["solo"],
                    _fx_in(t["fx"]),
                    _frozen_in(t.get("frozen")),
                )
            )
    except (KeyError, TypeError) as exc:
        raise ProjectFileError(f"arquivo de projeto danificado ({exc})") from exc
    return project, data.get("ui", {})


def _clips_out(clips: list[Clip]) -> list[dict[str, Any]]:
    return [{f.name: getattr(c, f.name) for f in fields(Clip)} for c in clips]


def _fx_out(fx: list[FxSlot]) -> list[dict[str, Any]]:
    return [{"kind": f.kind, "params": f.params, "bypass": f.bypass} for f in fx]


def _fx_in(fx: list[dict[str, Any]]) -> list[FxSlot]:
    return [FxSlot(f["kind"], dict(f["params"]), f["bypass"]) for f in fx]


def _frozen_in(frozen: dict[str, Any] | None) -> Frozen | None:
    if frozen is None:
        return None
    return Frozen([Clip(**c) for c in frozen["clips"]], _fx_in(frozen["fx"]))


def _resolve(source: dict[str, Any], folder: Path) -> str:
    """The relative path if that file exists, else the absolute one (which may be missing)."""
    if source.get("relative"):
        candidate = (folder / source["relative"]).resolve()
        if candidate.is_file():
            return str(candidate)
    return source["path"]


def save(project: Project, path: Path, ui: dict[str, Any] | None = None) -> None:
    """Writes atomically: a crash mid-save never leaves a half-written project."""
    path = Path(path)
    text = json.dumps(to_dict(project, path.parent, ui), ensure_ascii=False, indent=1)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load(path: Path) -> tuple[Project, dict[str, Any]]:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectFileError(f"não deu para ler o arquivo ({exc})") from exc
    if not isinstance(data, dict):
        raise ProjectFileError("não é um projeto do Dawvas")
    return from_dict(data, path.parent)
