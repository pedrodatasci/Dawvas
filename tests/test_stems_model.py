import numpy as np
import pytest

from dawvas.model.commands import STEM_TRACKS, add_stems
from dawvas.model.project import Clip, Project, Track


def test_stems_go_under_the_clip_track_which_is_muted_and_undo_restores() -> None:
    p = Project()
    s1 = p.add_source("/song.wav")
    clip = Clip(s1.id, start=48_000, length=96_000, source_offset=10_000, gain=0.5, fade_in=100)
    song, other = Track("song", [clip], volume_db=-3.0, pan=0.2), Track("other")
    p.tracks = [song, other]
    stems = [p.add_source("/stems/voz.wav"), p.add_source("/stems/violao.wav")]
    command = add_stems(p, clip, stems)
    command.redo(p)
    assert [t.name for t in p.tracks] == ["song", *STEM_TRACKS, "other"]
    assert song.mute
    for track, stem in zip(p.tracks[1:3], stems, strict=True):
        (c,) = track.clips
        assert (c.source_id, c.start, c.length, c.source_offset) == (stem.id, 48_000, 96_000, 0)
        assert (c.gain, c.fade_in, track.volume_db, track.pan) == (0.5, 100, -3.0, 0.2)
    command.undo(p)
    assert p.tracks == [song, other] and not song.mute


def test_a_clip_not_in_the_project_gives_nothing() -> None:
    p = Project()
    assert add_stems(p, Clip("s1", 0, 10), []) is None


def test_the_models_chunks_overlap_and_fade_into_each_other() -> None:
    """The model's config asks for no overlap: its 11 s chunks met end to end, two separate
    guesses of the voice joined at one sample, and the voice clicked there (Polly kurt: 22,
    33 and 44 s). The worker makes them overlap by OVERLAP_S, weighed by a window that goes
    to 0 at its edges, so one guess fades into the next."""
    pytest.importorskip("audio_separator")
    from audio_separator.separator.architectures import mdxc_separator

    from dawvas.stems.worker import MODEL_RATE, OVERLAP_S, _seamless_chunks

    _seamless_chunks()
    _seamless_chunks()  # the second time changes nothing
    chunk, overlap = 485_100, int(OVERLAP_S * MODEL_RATE)
    plan = mdxc_separator.MDXCSeparator._roformer_chunk_starts
    starts = plan(60 * MODEL_RATE, chunk, chunk)  # what the package asks for: no overlap
    assert starts[0] == 0 and starts[-1] == 60 * MODEL_RATE - chunk
    assert np.all(chunk - np.diff(starts) >= overlap)
    window = mdxc_separator.signal.windows.hamming(chunk)
    assert window[0] == window[-1] == 0.0
    length = 2 * chunk - overlap  # two guesses, 0 then 1, weighed as the package does
    result, counter = np.zeros(length), np.zeros(length)
    for guess, start in zip((0.0, 1.0), plan(length, chunk, chunk), strict=True):
        result[start : start + chunk] += guess * window
        counter[start : start + chunk] += window
    mixed = (result / np.maximum(counter, 1e-10))[100:-100]
    assert mixed[0] == 0.0 and mixed[-1] == 1.0 and np.abs(np.diff(mixed)).max() < 1e-3
