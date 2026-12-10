import numpy as np

from dawvas.audio.engine import FADE, AudioEngine
from dawvas.audio.mixer import MixSnapshot, PlayClip, PlayTrack

BLOCK = 256


def engine_with_dc(length: int = 10 * BLOCK) -> AudioEngine:
    engine = AudioEngine(blocksize=BLOCK)
    src = np.ones((1, length), np.float32)
    engine.set_snapshot(MixSnapshot((PlayTrack.of([PlayClip(src, 0, 0, length)]),)))
    return engine


def block(engine: AudioEngine) -> np.ndarray:
    out = np.full((BLOCK, 2), 9.0, np.float32)
    engine.process(out, BLOCK)
    return out


def test_silent_and_still_until_play() -> None:
    engine = engine_with_dc()
    assert np.all(block(engine) == 0)
    assert engine.position == 0 and not engine.playing


def test_play_fades_in_and_advances() -> None:
    engine = engine_with_dc()
    engine.play()
    out = block(engine)
    assert engine.playing and engine.position == BLOCK
    assert out[0, 0] == 0.0 and out[FADE - 1, 0] == 1.0
    assert np.all(np.diff(out[:FADE, 0]) >= 0)
    assert np.all(block(engine) == 1.0)  # no fade on the next block


def test_stop_fades_out_then_silence() -> None:
    engine = engine_with_dc()
    engine.play()
    block(engine)
    block(engine)
    engine.stop()
    out = block(engine)
    assert out[0, 0] == 1.0 and out[FADE - 1, 0] == 0.0
    assert np.all(out[FADE:] == 0)
    assert not engine.playing
    assert engine.position == 2 * BLOCK  # stopped where it was (no output latency here)
    assert np.all(block(engine) == 0)


def test_seek_while_playing_fades_out_then_in() -> None:
    engine = engine_with_dc()
    engine.play()
    block(engine)
    engine.seek(5 * BLOCK)
    out = block(engine)
    assert out[FADE - 1, 0] == 0.0
    assert engine.position == 5 * BLOCK and engine.playing
    assert block(engine)[0, 0] == 0.0  # new position fades in


def test_seek_while_stopped_just_moves() -> None:
    engine = engine_with_dc()
    engine.seek(1234)
    block(engine)
    assert engine.position == 1234 and not engine.playing


def test_stops_by_itself_at_the_end() -> None:
    engine = engine_with_dc(length=2 * BLOCK)
    engine.play()
    block(engine)
    block(engine)
    assert engine.playing
    assert np.all(block(engine) == 0)
    assert not engine.playing


def test_play_with_nothing_loaded_does_nothing() -> None:
    engine = AudioEngine(blocksize=BLOCK)
    engine.play()
    assert np.all(block(engine) == 0)
    assert not engine.playing


def test_load_is_measured() -> None:
    engine = engine_with_dc()
    engine.play()
    block(engine)
    assert engine.load_peak > 0


def test_loop_wraps_without_clicks_and_reports_heard_position() -> None:
    length = 40 * BLOCK
    engine = AudioEngine(blocksize=BLOCK)
    src = np.ones((1, length), np.float32)
    engine.set_snapshot(MixSnapshot((PlayTrack.of([PlayClip(src, 0, 0, length)]),)))
    start, end = 1000, 1000 + 3 * BLOCK + 77  # the end falls mid-block
    engine.set_loop((start, end))
    engine.seek(start)
    engine.play()
    out = np.concatenate([block(engine)[:, 0] for _ in range(20)])
    assert start <= engine.position < end  # 20 blocks later, still inside the loop
    assert np.max(np.abs(np.diff(out))) <= 1.0 / (FADE - 1) + 1e-6  # only smooth ramps
    assert out.min() == 0.0  # it does dip to silence at each jump
    engine._latency_frames = 500
    engine.position = start + 100  # just after a jump, the speakers still play the end
    assert engine.heard_position == end - 400


def test_loop_off_and_playing_past_the_loop() -> None:
    engine = engine_with_dc(length=20 * BLOCK)
    engine.set_loop((0, 2 * BLOCK))
    engine.seek(5 * BLOCK)  # starting after the loop end plays on normally
    engine.play()
    for _ in range(3):
        block(engine)
    assert engine.position == 8 * BLOCK
    engine.seek(0)
    engine.set_loop(None)
    for _ in range(4):
        block(engine)
    assert engine.position == 3 * BLOCK  # seek costs one fade-out block, then no loop
