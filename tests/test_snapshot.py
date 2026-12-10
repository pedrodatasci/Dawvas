import math

import numpy as np

from dawvas.audio.snapshot import MIN_DB, build_snapshot, db_to_gain, pan_gains
from dawvas.model.project import Clip, Project, Track

SRC = {"s1": np.ones((1, 100), np.float32)}


def project(*tracks: Track) -> Project:
    p = Project()
    p.tracks = list(tracks)
    return p


def track(**kw) -> Track:
    return Track("t", [Clip("s1", 0, 100)], **kw)


def test_pan_law_is_minus_3db_in_the_center() -> None:
    left, right = pan_gains(0.0)
    assert math.isclose(left, right) and math.isclose(20 * math.log10(left), -3.01, abs_tol=0.01)
    assert pan_gains(-1.0) == (1.0, pan_gains(-1.0)[1]) and pan_gains(-1.0)[1] < 1e-9


def test_fader_bottom_is_silence() -> None:
    assert db_to_gain(MIN_DB) == 0.0
    assert math.isclose(db_to_gain(-6.0), 0.501, abs_tol=1e-3)
    assert not build_snapshot(project(track(volume_db=MIN_DB)), SRC).tracks


def test_mute_and_solo() -> None:
    a, b, c = track(), track(solo=True), track(solo=True, mute=True)
    snap = build_snapshot(project(a, b, c), SRC)
    assert len(snap.tracks) == 1  # only b: a is not soloed, c is muted


def test_loading_clips_are_left_out() -> None:
    t = Track("t", [Clip("s1", 0, 100), Clip("s2", 0, 0)])
    snap = build_snapshot(project(t), SRC)
    assert len(snap.tracks[0].clips) == 1
