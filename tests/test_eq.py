import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

from dawvas.fx.chain import default_params
from dawvas.fx.eq import (
    BANDS,
    BELL,
    HIGH12,
    LOW48,
    LOW_SHELF,
    NOTCH,
    TYPES,
    Eq,
    band_specs,
    response,
)

RATE = 48000


def sine(freq: float, seconds: float = 1.0, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)[None].repeat(2, 0)


def run(eq: Eq, x: np.ndarray, block: int, each=None) -> np.ndarray:
    out = []
    for k, i in enumerate(range(0, x.shape[1], block)):
        if each is not None:
            each(k)
        out.append(eq.process(x[:, i : i + block].copy()))
    return np.concatenate(out, axis=1)


def make(**params: float) -> Eq:
    eq = Eq(RATE)
    eq.set_targets({**default_params("eq"), **params}, False, immediate=True)
    return eq


def one_band(kind: int, **values: float) -> dict[str, float]:
    """Band 3 only (the others flat or off), as ``kind``."""
    return {"b3_on": 1.0, "b3_type": float(kind), **{f"b3_{k}": v for k, v in values.items()}}


def level_db(y: np.ndarray) -> float:
    return 10 * np.log10(np.mean(y[0, RATE // 4 :].astype(np.float64) ** 2) / 0.045)


def test_a_flat_eq_leaves_the_sound_alone() -> None:
    x = sine(220)
    assert np.array_equal(run(make(), x, 512), x)


@pytest.mark.parametrize(
    "band, probe, expected",
    [
        (one_band(BELL, freq=1000.0, gain=6.0, q=1.0), 1000.0, 6.0),
        (one_band(BELL, freq=1000.0, gain=-9.0, q=4.0), 1000.0, -9.0),
        (one_band(LOW_SHELF, freq=200.0, gain=12.0), 50.0, 12.0),
        (one_band(NOTCH, freq=60.0, q=8.0), 60.0, -60.0),
        (one_band(LOW48, freq=200.0), 100.0, -48.0),  # an octave down
        (one_band(HIGH12, freq=1000.0), 4000.0, -24.0),  # two octaves up
    ],
)
def test_what_is_heard_matches_the_curve(band: dict, probe: float, expected: float) -> None:
    heard = level_db(run(make(**band), sine(probe, 2.0), 1024))
    drawn = response({**default_params("eq"), **band}, np.array([probe]), RATE)[0]
    if expected < -50:  # the notch: a true zero on the curve, very deep in the sound
        assert heard < -50 and drawn < -50
        return
    assert heard == pytest.approx(drawn, abs=0.2)
    assert heard == pytest.approx(expected, abs=2.5)


@pytest.mark.parametrize("kind", range(len(TYPES)))
def test_every_type_works_in_blocks_and_glides_without_zipper(kind: int) -> None:
    rng = np.random.default_rng(kind)
    x = (rng.standard_normal((2, RATE)) * 0.1).astype(np.float32)
    band = one_band(kind, freq=700.0, gain=9.0, q=3.0)
    whole = make(**band).process(x.copy())
    for block in (64, 300, 1024):
        np.testing.assert_allclose(run(make(**band), x, block), whole, atol=1e-5)

    x = sine(220, 2.0)
    specs = band_specs(2)

    def jumps(y: np.ndarray) -> float:
        """Below 14 kHz: a shelf or cut gliding past ~18 kHz at +15 dB leaves a -75 dB
        whisper up there (any biquad does); a zipper is broadband and would show here."""
        heard = sosfiltfilt(butter(8, 14000, fs=RATE, output="sos"), y[0].astype(np.float64))
        return float(np.abs(np.diff(heard[RATE // 10 : -RATE // 10], 2)).max())

    eq = make(**one_band(kind))
    moving = eq.params

    def turn(k: int) -> None:
        for spec in specs:
            moving[spec.name].target = spec.from_norm(min(k * 1024 / RATE, 1.0))

    swept = jumps(run(eq, x, 1024, turn))
    ends = [make(**one_band(kind), **{s.name: s.from_norm(n) for s in specs}) for n in (0, 1)]
    steady = max(jumps(run(e, x, 1024)) for e in ends)
    assert np.isfinite(swept) and swept < 2 * steady + 0.01


def test_switching_a_band_or_its_type_while_playing_does_not_click() -> None:
    x = sine(220, 2.0)
    params = {**default_params("eq"), **one_band(BELL, freq=220.0, gain=15.0, q=2.0)}
    eq = make(**{**params, "b3_on": 0.0})

    def switch(k: int) -> None:
        if k == 20:
            eq.set_targets(params, False, immediate=False)  # on
        if k == 50:
            eq.set_targets({**params, "b3_type": float(LOW48)}, False, immediate=False)

    y = run(eq, x, 1024, switch)
    loud = make(**params)
    steady = np.abs(np.diff(run(loud, x, 1024)[0, RATE // 4 :], 2)).max()
    assert np.abs(np.diff(y[0], 2)).max() < 2 * steady + 0.01  # switched hard: ~1
    assert level_db(y[:, 25 * 1024 : 49 * 1024]) > 14  # the bell is on
    assert level_db(y[:, -RATE // 2 - RATE // 4 :]) < -1  # now a 48 dB low cut at 220 Hz: -3 dB


def test_every_band_has_its_keys_and_old_projects_load() -> None:
    params = default_params("eq")
    assert len(params) == BANDS * 5
    eq = Eq(RATE)
    eq.set_targets({"b2_gain": 6.0}, False, immediate=True)  # missing keys: defaults
    assert level_db(run(eq, sine(60, 1.0), 1024)) > 3
