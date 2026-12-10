"""Pedal presets: ``~/.dawvas/presets/<pedal>/<name>.json`` with the knob values."""

from __future__ import annotations

import json
import re
from pathlib import Path

PRESETS_DIR = Path.home() / ".dawvas" / "presets"


def _file(kind: str, name: str, root: Path) -> Path:
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "preset"
    return root / kind / f"{safe}.json"


def list_presets(kind: str, root: Path = PRESETS_DIR) -> list[str]:
    folder = root / kind
    return sorted(f.stem for f in folder.glob("*.json")) if folder.is_dir() else []


def save_preset(kind: str, name: str, params: dict[str, float], root: Path = PRESETS_DIR) -> Path:
    path = _file(kind, name, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": kind, "params": params}, indent=1), encoding="utf-8")
    return path


def load_preset(kind: str, name: str, root: Path = PRESETS_DIR) -> dict[str, float]:
    """The saved values (only numbers; a broken file raises ValueError)."""
    data = json.loads(_file(kind, name, root).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("kind") != kind:
        raise ValueError(f"não é um preset de {kind}")
    return {k: float(v) for k, v in data.get("params", {}).items()}
