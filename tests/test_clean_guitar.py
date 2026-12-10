import numpy as np
import pytest

from dawvas.clean.guitar import GuitarClean
from dawvas.clean.hum import find_hum, remove_hum
from guitar_take import RATE, SPANS, guitar_take, rms_db

LOW = (100, 1000)  # where the strings' body is
TREBLE = (1500, 8000)  # where a squeak is


def clean(x: np.ndarray, **params: float) -> np.ndarray:
    return GuitarClean.process(x, RATE, params, lambda _: None)


@pytest.fixture(scope="module")
def take() -> dict[str, np.ndarray]:
    return guitar_take()


def change_db(before: np.ndarray, after: np.ndarray, span: str, band=None) -> float:
    return rms_db(after, SPANS[span], band) - rms_db(before, SPANS[span], band)


def test_defaults_take_out_hiss_hum_and_squeak_but_not_the_guitar(take) -> None:
    x = take["mix"]
    y = clean(x)
    assert y.shape == x.shape and y.dtype == np.float32 and np.isfinite(y).all()
    assert change_db(x, y, "room") < -20  # hum and hiss before playing
    assert change_db(x, y, "squeak", TREBLE) < -8  # RANGIDO 12 dB
    assert abs(change_db(x, y, "body", LOW)) < 0.5
    assert abs(change_db(x, y, "tail", LOW)) < 1.0  # a ringing note's tail is not gated
    assert abs(change_db(x, y, "attack", TREBLE)) < 1.0  # a strum's own treble stays


def test_knobs_at_zero_only_high_pass(take) -> None:
    x = take["mix"]
    y = clean(x, noise=0, squeak=0, hum=0)
    for span, band in (("body", LOW), ("squeak", TREBLE), ("attack", TREBLE)):
        assert abs(change_db(x, y, span, band)) < 0.3
    assert change_db(x, y, "room") > -3  # only the 60 Hz line, a bit, by the high-pass


def test_more_noise_knob_takes_out_more(take) -> None:
    x = take["guitar"] + take["hiss"]
    rooms = [change_db(x, clean(x, noise=v, squeak=0, hum=0), "room") for v in (5, 15, 30)]
    assert rooms[0] > rooms[1] > rooms[2]
    assert rooms[2] < -25


def test_listening_to_what_goes_plus_what_stays_is_the_input(take) -> None:
    x = take["mix"]
    np.testing.assert_allclose(clean(x) + clean(x, listen=1), x, atol=1e-5)


def test_stereo_short_and_silent() -> None:
    rng = np.random.default_rng(3)
    x = (0.01 * rng.standard_normal((2, RATE))).astype(np.float32)  # too short to look for hum
    y = clean(x)
    assert y.shape == x.shape and np.isfinite(y).all()
    silent = np.zeros((1, RATE), np.float32)
    assert not clean(silent).any() and not clean(silent, listen=1).any()


def test_hum_is_found_at_50_or_60_and_not_in_a_clean_guitar(take) -> None:
    hum = find_hum(take["mix"][0], RATE)
    assert hum is not None and abs(hum[0] - 60.02) < 0.05 and hum[1][:3] == [1, 2, 3]
    assert find_hum((take["guitar"] + take["hiss"])[0], RATE) is None
    t = np.arange(6 * RATE) / RATE
    fifty = sum(np.sin(2 * np.pi * 49.97 * k * t) / k for k in (1, 2, 3, 4)) * 0.01
    noisy = fifty + 1e-3 * np.random.default_rng(4).standard_normal(t.size)
    found = find_hum(noisy, RATE)
    assert found is not None and abs(found[0] - 49.97) < 0.05


def test_hum_removal_does_not_ring_around_a_strum(take) -> None:
    x = take["mix"]
    y = remove_hum(x, RATE, *find_hum(x[0], RATE), 1.0)
    left = y - take["guitar"] - take["hiss"] - take["squeak"]  # what is left of the hum
    hum_db = rms_db(take["hum"], SPANS["room"])
    assert rms_db(left, (0.0, 0.2)) < hum_db - 20  # the file's start
    assert rms_db(left, (0.6, 0.99)) < hum_db - 20  # right before the first strum
    assert rms_db(left, (6.0, 9.8)) < hum_db - 30
    assert (
        rms_db(take["guitar"] - remove_hum(take["guitar"], RATE, 60.02, [1, 2, 3, 5], 1.0), (0, 10))
        < rms_db(take["guitar"], (0, 10)) - 40
    )  # the notes are left alone
