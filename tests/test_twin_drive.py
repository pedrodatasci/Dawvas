import numpy as np
import pytest

from dawvas.fx.twin_drive import TwinDrive

RATE = 48000
BOTH = {"a_on": 1.0, "b_on": 1.0}


def make(**params) -> TwinDrive:
    effect = TwinDrive(RATE)
    effect.set_targets(params, False, immediate=True)
    return effect


def run(effect, x: np.ndarray, block: int) -> np.ndarray:
    return np.concatenate(
        [effect.process(x[:, i : i + block].copy()) for i in range(0, x.shape[1], block)], axis=1
    )


def sine(hz: float, amp: float = 0.4, seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)[None].repeat(2, 0)


def level_at(y: np.ndarray, hz: float) -> float:
    """Amplitude of the ``hz`` component (1 s of signal: 1 Hz bins)."""
    spectrum = np.abs(np.fft.rfft(y * np.hanning(y.size))) / (y.size / 4)
    return float(spectrum[round(hz)])


@pytest.mark.parametrize("block", [64, 1024])
def test_both_sides_in_blocks_equal_one_go(block: int) -> None:
    x = sine(196.0) + sine(3000.0, 0.1)
    whole = make(**BOTH).process(x.copy())
    np.testing.assert_allclose(run(make(**BOTH), x, block), whole, atol=1e-6)


def test_footswitching_a_side_while_playing_does_not_click() -> None:
    x = sine(220.0, 0.3, 2.0)
    effect = make(a_on=0.0, b_on=0.0)
    out = []
    for k, i in enumerate(range(0, x.shape[1], 1024)):
        if k in (20, 50):  # MONSTRO on, then MÉDICO on
            effect.set_targets({"b_on": 1.0, "a_on": float(k == 50)}, False, immediate=False)
        out.append(effect.process(x[:, i : i + 1024].copy()))
    y = np.concatenate(out, axis=1)[0]
    steady = np.abs(np.diff(run(make(**BOTH), x, 1024)[0, RATE:], 2)).max()
    assert np.abs(np.diff(y[RATE // 10 :], 2)).max() < 2 * steady + 0.01
    off = make(a_on=0.0, b_on=0.0)
    block = x[:, :1024].copy()
    assert np.array_equal(off.process(block), block)  # both off: the guitar as it was


def alias_db(y: np.ndarray, hz: float) -> float:
    """The loudest audible component between the harmonics of ``hz``, against the loudest
    harmonic: what folded back from above Nyquist (out-of-tune noise)."""
    spectrum = np.abs(np.fft.rfft(y * np.hanning(y.size)))
    freqs = np.fft.rfftfreq(y.size, 1 / RATE)
    harmonic = np.abs(freqs / hz - np.round(freqs / hz)) * hz < 60
    audible = (freqs > 100) & (freqs < 18_000)
    return 20 * np.log10(spectrum[audible & ~harmonic].max() / spectrum[audible & harmonic].max())


@pytest.mark.parametrize(("hz", "drive"), [(330.0, 1.0), (2600.0, 0.5)])
def test_oversampling_keeps_the_aliasing_down(hz: float, drive: float) -> None:
    """Without it: -44 dB (an E4 at full MONSTRO) and -28 dB (a high note): audible."""
    params = {"a_on": 0.0, "b_on": 1.0, "b_drive": drive, "b_level": 0.0}
    y = run(make(**params), sine(hz, 0.5), 1024)[0]
    assert alias_db(y, hz) < -60


def test_medico_keeps_the_bass_clean_and_drives_the_mids() -> None:
    def played(hz: float) -> tuple[float, float]:
        y = run(make(a_drive=0.3, a_tone=1.0, a_level=0.0), sine(hz, 0.2), 1024)[0]
        return level_at(y, hz), level_at(y, 3 * hz) / level_at(y, hz)

    bass, bass_dirt = played(82.0)
    _, mid_dirt = played(1000.0)
    assert bass == pytest.approx(0.2, rel=0.25) and bass_dirt < 0.01  # the low E: clean
    assert mid_dirt > 0.05  # the mids: driven


def test_monstro_bass_and_treble_knobs_shape_the_sound() -> None:
    x = sine(110.0, 0.4)

    def ratio(**params) -> float:
        y = run(make(a_on=0.0, b_on=1.0, **params), x, 1024)[0]
        return level_at(y, 110.0) / level_at(y, 3850.0)  # a high odd harmonic

    flat = ratio()
    assert ratio(b_bass=12.0) > 2.0 * flat
    assert ratio(b_treble=12.0) < 0.5 * flat


def test_a_mono_take_worked_on_once_is_what_both_channels_give(monkeypatch) -> None:
    """Mono blocks run on one channel; a block that turns stereo picks up from there."""
    x = sine(196.0, 0.5, 0.5)
    x[1, x.shape[1] // 2 :] *= 0.5  # stereo from the middle on
    fast = run(make(**BOTH), x, 1024)
    import dawvas.fx.twin_drive as td

    monkeypatch.setattr(td.np, "array_equal", lambda a, b: False)  # always both channels
    slow = run(make(**BOTH), x, 1024)
    np.testing.assert_allclose(fast, slow, atol=1e-6)
