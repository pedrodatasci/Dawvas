import json
import shutil

import pytest

from dawvas.model import serialization
from dawvas.model.project import Clip, FxSlot, Project, Track
from dawvas.model.serialization import ProjectFileError


def sample(folder) -> Project:
    audio = folder / "audio"
    audio.mkdir(parents=True)
    (audio / "voz.wav").write_bytes(b"x")
    p = Project(bpm=97.5, beats_per_bar=3, master_limiter=False)
    src = p.add_source(str(audio / "voz.wav"))
    src.frames = 480_000
    clip = Clip(src.id, 1000, 5000, 200, 0.7071, 64, 1234)
    p.tracks = [
        Track("Voz ção", [clip], -3.5, 0.25, True, False, [FxSlot("drive", {"gain": 0.5})]),
        Track("vazia"),
    ]
    return p


def dump(p: Project) -> str:
    """Everything that defines the project, for comparison."""
    return json.dumps(serialization.to_dict(p, serialization.Path("/")), sort_keys=True)


def test_round_trip_is_exact(tmp_path) -> None:
    p = sample(tmp_path)
    ui = {"loop": [10, 20], "snap": True}
    serialization.save(p, tmp_path / "song.dawvas", ui)
    loaded, loaded_ui = serialization.load(tmp_path / "song.dawvas")
    assert dump(loaded) == dump(p)
    assert loaded_ui == ui
    assert not list(tmp_path.glob("*.tmp"))  # written atomically


def test_moving_the_whole_folder_uses_relative_paths(tmp_path) -> None:
    p = sample(tmp_path / "a")
    serialization.save(p, tmp_path / "a" / "song.dawvas")
    shutil.move(tmp_path / "a", tmp_path / "b")
    loaded, _ = serialization.load(tmp_path / "b" / "song.dawvas")
    assert loaded.sources["s1"].path == str((tmp_path / "b" / "audio" / "voz.wav").resolve())


def test_moving_only_the_project_file_uses_absolute_paths(tmp_path) -> None:
    p = sample(tmp_path / "a")
    serialization.save(p, tmp_path / "a" / "song.dawvas")
    (tmp_path / "elsewhere").mkdir()
    shutil.move(tmp_path / "a" / "song.dawvas", tmp_path / "elsewhere" / "song.dawvas")
    loaded, _ = serialization.load(tmp_path / "elsewhere" / "song.dawvas")
    assert loaded.sources["s1"].path == p.sources["s1"].path


def test_missing_file_keeps_its_path(tmp_path) -> None:
    p = sample(tmp_path)
    serialization.save(p, tmp_path / "song.dawvas")
    (tmp_path / "audio" / "voz.wav").unlink()
    loaded, _ = serialization.load(tmp_path / "song.dawvas")
    assert loaded.sources["s1"].path == p.sources["s1"].path  # shown as missing, can be relinked


@pytest.mark.parametrize(
    "content",
    ["not json", "[1, 2]", '{"format": "other"}', '{"format": "dawvas", "version": 99}',
     '{"format": "dawvas", "version": 1, "rate": 48000}'],
)  # fmt: skip
def test_bad_files_raise_a_friendly_error(tmp_path, content: str) -> None:
    (tmp_path / "x.dawvas").write_text(content, encoding="utf-8")
    with pytest.raises(ProjectFileError):
        serialization.load(tmp_path / "x.dawvas")
