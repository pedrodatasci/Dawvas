from dawvas.model.commands import RemoveClips, add_files, move_clips, set_param
from dawvas.model.project import Clip, Project, Track


def project_with(*tracks: list[Clip]) -> Project:
    p = Project()
    p.tracks = [Track(f"t{i}", list(clips)) for i, clips in enumerate(tracks)]
    return p


def state(p: Project) -> list:
    return [(t.name, [(c.source_id, c.start, c.length) for c in t.clips]) for t in p.tracks]


def test_add_files_below_tracks_creates_one_track_per_file() -> None:
    p = Project()
    sources = [p.add_source(f"/x/{n}.wav") for n in ("bateria", "voz")]
    cmd = add_files(p, sources, frame=1000, row=0)
    cmd.redo(p)
    assert [t.name for t in p.tracks] == ["bateria", "voz"]
    assert all(t.clips[0].start == 1000 for t in p.tracks)
    cmd.undo(p)
    assert p.tracks == []


def test_add_files_on_existing_track_fills_down_then_creates() -> None:
    p = project_with([], [])
    sources = [p.add_source(f"/x/{n}.wav") for n in "abc"]
    add_files(p, sources, frame=0, row=1).redo(p)
    assert [len(t.clips) for t in p.tracks] == [0, 1, 1, 1]
    assert [t.name for t in p.tracks[2:]] == ["b", "c"]


def test_add_source_reuses_same_path() -> None:
    p = Project()
    assert p.add_source("/a.wav") is p.add_source("/a.wav")
    assert p.add_source("/b.wav").id == "s2"


def test_move_clips_across_tracks_and_undo() -> None:
    a, b, c = Clip("s1", 100, 50), Clip("s1", 500, 50), Clip("s1", 900, 50)
    p = project_with([a, b, c], [])
    before = state(p)
    cmd = move_clips(p, [c, a], dframes=1000, drows=1)
    cmd.redo(p)
    assert a in p.tracks[1].clips and a.start == 1100
    cmd.undo(p)
    assert state(p) == before


def test_move_is_clamped_to_zero_and_existing_tracks() -> None:
    a, b = Clip("s1", 100, 50), Clip("s1", 300, 50)
    p = project_with([a], [b])
    cmd = move_clips(p, [a, b], dframes=-1000, drows=5)
    cmd.redo(p)
    assert (a.start, b.start) == (0, 200)  # the earliest clip stops at 0, keeping spacing
    assert a in p.tracks[0].clips and b in p.tracks[1].clips  # no room to go down
    assert move_clips(p, [a], 0, 0) is None


def test_remove_restores_order() -> None:
    clips = [Clip("s1", i * 10, 5) for i in range(3)]
    p = project_with(clips)
    cmd = RemoveClips([(p.tracks[0], clips[1])])
    cmd.redo(p)
    assert p.tracks[0].clips == [clips[0], clips[2]]
    cmd.undo(p)
    assert p.tracks[0].clips == clips


def test_fader_drag_merges_into_one_step() -> None:
    p = project_with([])
    track = p.tracks[0]
    first = set_param(track, "volume_db", -3.0)
    first.redo(p)
    second = set_param(track, "volume_db", -6.0)
    second.redo(p)
    assert first.try_merge(second)
    first.undo(p)
    assert track.volume_db == 0.0
    mute = set_param(track, "mute", True)
    assert not mute.try_merge(set_param(track, "mute", False))
