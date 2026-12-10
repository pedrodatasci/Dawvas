import numpy as np
import pytest

from dawvas.clean import notes, pitch
from dawvas.clean.notes import AUTO, LEAVE, find_notes
from dawvas.clean.tuner import SCALES, VoiceTuner
from dawvas.fx.chain import default_params
from dawvas.fx.params import ParamSpec
from dawvas.model.pedals import add_pedal, move_pedal, offline_of
from dawvas.model.project import Project, Track
from voice_take import SPANS, voice_take

RATE = 48000


def sung(hz: float, cents: float, vibrato: float = 25.0, seconds: float = 2.0) -> np.ndarray:
    """A held note ``cents`` off ``hz``, with vibrato (cents) at 5.5 Hz."""
    t = np.arange(int(RATE * seconds)) / RATE
    f0 = hz * 2 ** ((cents + vibrato * np.sin(2 * np.pi * 5.5 * t)) / 1200)
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    tone = sum(np.sin(k * phase) / k for k in range(1, 30) if k * hz < 10000)
    y = tone * np.minimum(1, np.minimum(t, t[-1] - t) / 0.02)
    return (0.3 * y / np.sqrt(np.mean(y**2))).astype(np.float32)[None]


def melody(notes_and_beats: list[tuple[float, float]], cents: float = 0.0) -> np.ndarray:
    """Sung notes (MIDI number, beats of 0.25 s) with short gaps between them."""
    parts = []
    for note, beats in notes_and_beats:
        n = int(0.25 * beats * RATE)
        t = np.arange(n) / RATE
        hz = 440 * 2 ** ((note - 69) / 12 + cents / 1200)
        tone = sum(np.sin(2 * np.pi * k * hz * t) / k for k in range(1, 12))
        parts += [0.2 * tone * np.minimum(1, np.minimum(t, t[-1] - t) / 0.02), np.zeros(2400)]
    return np.concatenate(parts).astype(np.float32)[None]


E_MINOR_TUNE = [(64, 4), (67, 2), (66, 2), (64, 2), (62, 2), (59, 2), (64, 4), (71, 2),
                (69, 2), (67, 2), (66, 2), (64, 4), (60, 2), (59, 2), (64, 6)]  # fmt: skip


def tune(audio: np.ndarray, **params: float) -> np.ndarray:
    return VoiceTuner.process(audio, RATE, {**default_params("tuner"), **params}, lambda v: None)


def held_cents(audio: np.ndarray, hz: float) -> np.ndarray:
    """Cents from ``hz`` of every sung frame between 0.3 and 1.7 s."""
    f0 = pitch.track(audio[0], RATE)
    times = pitch.frame_times(len(f0))
    held = (times > 0.3) & (times < 1.7) & (f0 > 0)
    return 1200 * np.log2(f0[held] / hz)


def test_pitch_tracking_is_accurate_and_knows_voice_from_breath() -> None:
    f0 = pitch.track(voice_take()["mix"][0], RATE)
    times = pitch.frame_times(len(f0))
    true = 196.0 * (1 + 0.01 * np.sin(2 * np.pi * 5.5 * times))
    a, b = SPANS["voice"]
    part = (times > a) & (times < b)
    assert np.all(f0[part] > 0) and np.abs(1200 * np.log2(f0[part] / true[part])).max() < 5
    for name in ("gap", "breath", "sibilant"):
        a, b = SPANS[name]
        assert np.all(f0[(times > a) & (times < b)] == 0), name


def test_a_note_sung_between_two_semitones_stays_one_note() -> None:
    """The warble: C#4 + 45 cents with a wide vibrato crosses into D4 and back all the time;
    a frame-by-frame tuner flips between the two, this one sees one note."""
    found = find_notes(pitch.track(sung(277.18, 45, vibrato=35)[0], RATE))
    held = [n for n in found if n.end - n.start >= notes.MIN_NOTE]
    assert len(held) == 1 and abs(held[0].center - (61 + 0.45)) < 0.05


def test_every_sung_note_is_found_once() -> None:
    found = find_notes(pitch.track(melody(E_MINOR_TUNE, cents=30)[0], RATE))
    held = [n for n in found if n.end - n.start >= notes.MIN_NOTE]
    assert [round(n.center - 0.3) for n in held] == [m for m, _ in E_MINOR_TUNE]


def test_each_note_moves_as_a_whole_and_keeps_its_vibrato() -> None:
    voice = sung(220.0, 30)  # A3, 30 cents sharp, in C major
    before, after = held_cents(voice, 220.0), held_cents(tune(voice, key=0.0), 220.0)
    assert abs(np.median(after)) < 3  # on the note
    assert 0.85 < after.std() / before.std() < 1.15  # the vibrato is the singer's
    n = min(before.size, after.size)
    assert np.std(after[:n] - before[:n]) < 3  # one shift for the whole note: no warble


def test_a_tune_lands_on_the_scale_note_by_note() -> None:
    voice = melody(E_MINOR_TUNE, cents=30)
    out = tune(voice, key=4.0, scale=1.0)  # Mi menor
    f0 = pitch.track(out[0], RATE)
    held = [n for n in find_notes(f0) if n.end - n.start >= notes.MIN_NOTE]
    assert len(held) == len(E_MINOR_TUNE)
    assert max(abs(n.center - m) for n, (m, _) in zip(held, E_MINOR_TUNE, strict=True)) < 0.06


def test_a_clear_note_outside_the_scale_is_kept_and_the_scale_settles_the_doubtful() -> None:
    """A blue note sung on pitch stays (E major has no G, but G4 - 5 cents goes to G4); a
    note between two semitones goes to the one in the scale (G4 + 40 -> G#4, not G4)."""
    e_major = [(4 + s) % 12 for s in SCALES["maior"]]
    sung = [notes.Note(0, 40, 67 - 0.05), notes.Note(50, 90, 67 + 0.40), notes.Note(100, 140, 65.7)]
    assert notes.targets(sung, e_major, 0.0, {}) == [67.0, 68.0, 66.0]
    assert notes.targets(sung, e_major, -0.1, {})[0] == 66.9  # on the band's tuning


def test_moving_from_note_to_note_does_not_click_or_drift() -> None:
    """Legato notes, each off by a different amount: the shift changes between them. A
    varying Rubber Band shift clicked there (broadband bursts) and came back late; each
    note is now rendered with its own fixed shift and crossfaded."""
    from scipy import signal

    offs = [(64, 30), (67, -35), (66, 25), (64, -30), (62, 40), (64, 20)]
    hz = np.repeat([440 * 2 ** ((m - 69) / 12 + c / 1200) for m, c in offs], int(0.6 * RATE))
    t = np.arange(hz.size) / RATE
    hz = np.convolve(
        hz * 2 ** (20 * np.sin(2 * np.pi * 5.5 * t) / 1200), np.ones(480) / 480, "same"
    )
    phase = 2 * np.pi * np.cumsum(hz) / RATE
    tone = sum(np.sin(k * phase) / k for k in range(1, 40) if k * hz.max() < 9000)
    voice = (0.2 * tone * np.minimum(1, np.minimum(t, t[-1] - t) / 0.05)).astype(np.float32)[None]
    out = tune(voice, key=4.0, scale=1.0)
    high = signal.butter(8, 13000, "highpass", fs=RATE, output="sos")
    burst = lambda y: np.sqrt(signal.sosfiltfilt(high, y[0]) ** 2).max()  # noqa: E731
    assert burst(out) < 1e-4  # the old way: 0.017
    held = lambda y: [n.start for n in VoiceTuner.analyse(y, RATE)[1] if n.end - n.start > 40]  # noqa: E731
    before, after = held(voice), held(out)
    assert len(before) == len(after) == len(offs)
    assert max(abs(a - b) for a, b in zip(before, after, strict=True)) <= 2  # 10 ms


def test_correction_tolerance_and_untouched_audio() -> None:
    voice = sung(220.0, 30, vibrato=0)
    half = held_cents(tune(voice, key=0.0, amount=0.5), 220.0)
    assert abs(np.median(half) - 15) < 3  # CORREÇÃO: half way
    assert np.array_equal(tune(voice, amount=0.0), voice)
    close = sung(220.0, 6, vibrato=0)
    assert np.array_equal(tune(close, key=0.0, tolerance=10.0), close)  # already in tune
    assert not np.array_equal(tune(close, key=0.0, tolerance=0.0), close)


def test_a_note_can_be_sent_elsewhere_or_left_alone_by_hand() -> None:
    voice = sung(220.0, 30, vibrato=0)
    _, found = VoiceTuner.analyse(voice, RATE)
    (note,) = [n for n in found if n.end - n.start >= notes.MIN_NOTE]
    moved = held_cents(tune(voice, key=0.0, **{f"n:{note.key_frame}": 59.0}), 220.0)
    assert abs(np.median(moved) - 200) < 4  # sent up to B3 by hand
    left = tune(voice, key=0.0, **{f"n:{note.key_frame}": LEAVE})
    assert np.array_equal(left, voice)
    auto = held_cents(tune(voice, key=0.0, **{f"n:{note.key_frame}": AUTO}), 220.0)
    assert abs(np.median(auto)) < 3


def test_silence_and_breaths_between_phrases_stay_untouched() -> None:
    take = voice_take()["mix"]
    out = tune(take, key=7.0, ref=20.0)  # the band 20 cents sharp: the G3 voice moves up
    fade = notes.TAIL * pitch.HOP / pitch.RATE  # the shift fades out over the release
    for part in ("gap", "breath"):
        a, b = (round(s * RATE) for s in (SPANS[part][0] + fade, SPANS[part][1]))
        np.testing.assert_array_equal(out[:, a:b], take[:, a:b], err_msg=part)
    a, b = (round(s * RATE) for s in SPANS["voice"])
    assert not np.array_equal(out[:, a:b], take[:, a:b])


def test_each_source_keeps_only_its_own_notes() -> None:
    params = {"key": 2.0, "n:s1:40": 60.0, "n:s2:40": 62.0, "n:s1:90": LEAVE}
    assert VoiceTuner.for_source(params, "s1") == {"key": 2.0, "n:40": 60.0, "n:90": LEAVE}
    assert VoiceTuner.for_source(params, "s3") == {"key": 2.0}


def test_the_tuner_goes_after_the_cleaner_and_live_pedals_after_both() -> None:
    track, p = Track("voz"), Project()
    for kind in ("delay", "tuner", "voice_clean"):
        add_pedal(track, kind, default_params(kind)).redo(p)
    assert [s.kind for s in track.fx] == ["voice_clean", "tuner", "delay"]
    assert [s.kind for s in offline_of(track)] == ["voice_clean", "tuner"]
    assert add_pedal(track, "tuner", {}) is None and add_pedal(track, "guitar_clean", {}) is None
    assert move_pedal(track, track.fx[1], 2) is None
    add_pedal(track, "drive", default_params("drive")).redo(p)
    move_pedal(track, track.fx[3], 0).redo(p)
    assert [s.kind for s in track.fx] == ["voice_clean", "tuner", "drive", "delay"]


def test_note_knob_clicks_into_notes() -> None:
    spec = ParamSpec("key", "TOM", 0.0, 11.0, 0.0, unit="nota", step=1.0)
    assert spec.from_norm(0.5) == 6.0 and spec.text(6.0) == "Fá#"
    assert spec.text(9.4) == "Lá" and spec.to_norm(11.0) == 1.0


@pytest.mark.parametrize("scale", range(len(SCALES)))
def test_every_scale_tunes_without_errors(scale: int) -> None:
    take = voice_take()["mix"]
    out = tune(take, scale=float(scale), key=4.0)
    assert out.shape == take.shape and np.all(np.isfinite(out))


def test_the_key_is_found_from_the_singing() -> None:
    from dawvas.clean.key import estimate_key

    key, scale, confidence = estimate_key(melody(E_MINOR_TUNE), RATE)
    assert (key, scale) == (4, 1) and confidence > 0.6  # Mi menor
    flat = melody(E_MINOR_TUNE, cents=-40)
    assert estimate_key(flat, RATE, reference_cents=-40.0)[:2] == (4, 1)
    assert estimate_key(np.zeros((1, RATE), np.float32), RATE) is None


def test_the_other_tracks_notes_count_for_the_key() -> None:
    from dawvas.clean.key import estimate_key

    t = np.arange(2 * RATE) / RATE
    triads = [(52, 56, 59), (57, 61, 64), (59, 63, 66)] * 2  # Mi, Lá, Si
    band = [sum(np.sin(2 * np.pi * 440 * 2 ** ((n - 69) / 12) * t) for n in c) for c in triads]
    band = (0.1 * np.concatenate(band)).astype(np.float32)[None]
    voice = melody([(64, 4), (66, 4), (64, 4), (68, 4)])
    key, scale, alone = estimate_key(voice, RATE)
    assert (key, scale) == (4, 0)  # Mi maior
    key, scale, together = estimate_key(voice, RATE, 0.0, [band])
    assert (key, scale) == (4, 0) and together > alone + 0.1


def test_the_shift_glides_between_notes_in_small_fixed_steps() -> None:
    """A jump of 55 cents between two notes in the middle of a line sounded like a machine:
    it becomes a staircase of renders at most GLIDE_STEP apart, over GLIDE_S."""
    from dawvas.clean import shift

    curve = np.concatenate([np.full(9600, 0.3), np.full(9600, -0.25)])
    glided = np.round(shift._glide(curve, RATE) / shift.GRID) * shift.GRID
    jumps = np.abs(np.diff(glided))
    assert np.count_nonzero(jumps) >= 3 and jumps.max() <= shift.GLIDE_STEP + shift.GRID
    changes = np.flatnonzero(jumps)
    assert (changes[-1] - changes[0]) / RATE <= shift.GLIDE_S


def test_the_bands_tuning_is_measured_on_the_other_tracks() -> None:
    from dawvas.clean.key import estimate_reference

    chords = np.concatenate([melody([(n, 8)], cents=-12.0) for n in (52, 57, 59, 64, 55)], axis=1)
    assert abs(estimate_reference([chords], RATE) + 12) < 2
    assert estimate_reference([melody([(57, 8)])], RATE) == pytest.approx(0, abs=2)
    noise = np.random.default_rng(0).standard_normal((1, RATE * 5)).astype(np.float32)
    assert estimate_reference([noise], RATE) == 0.0 and estimate_reference([], RATE) == 0.0


def test_the_tuner_follows_the_bands_tuning() -> None:
    voice = sung(220.0 * 2 ** (-12 / 1200), 25, vibrato=0)  # band at -12 cents, voice +25 off
    tuned = held_cents(tune(voice, key=0.0, ref=-12.0), 220.0)
    assert abs(np.median(tuned) + 12) < 2  # onto the band's A, not 440's


def test_the_pedal_shows_key_and_scale(qapp) -> None:
    from dawvas.fx.chain import pedal_class
    from dawvas.model.project import FxSlot
    from dawvas.ui.pedals.pedal import PedalWidget

    slot = FxSlot("tuner", {**default_params("tuner"), "key": 9.0, "scale": 1.0})
    pedal = PedalWidget(slot, pedal_class("tuner"), seed=1)
    assert pedal.switch_button.text() == "Lá menor"
    assert pedal.knobs["key"].toolTip() == "TOM: Lá"
    assert [s.label for s in pedal_class("tuner").SPECS] == ["TOM", "CORREÇÃO", "TOLERÂNCIA"]
    opened = []
    pedal.opened.connect(opened.append)
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    QTest.mouseDClick(pedal, Qt.MouseButton.LeftButton, pos=QPoint(78, 200))
    assert opened == [slot]
