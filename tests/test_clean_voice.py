import numpy as np
import pytest

from dawvas.clean import CLEANERS
from dawvas.clean.stft import Stft
from dawvas.clean.voice import VoiceClean
from dawvas.model.pedals import OFFLINE_KINDS
from voice_take import RATE, SPANS, rms_db, voice_take


def clean(x: np.ndarray, **params: float) -> np.ndarray:
    return VoiceClean.process(x, RATE, params, lambda _: None)


@pytest.fixture(scope="module")
def take() -> dict[str, np.ndarray]:
    return voice_take()


def change_db(before: np.ndarray, after: np.ndarray, span: str, band=None) -> float:
    return rms_db(after, SPANS[span], band) - rms_db(before, SPANS[span], band)


def test_stft_gives_the_input_back() -> None:
    x = np.random.default_rng(1).standard_normal((2, 12_345)).astype(np.float32)
    st = Stft(x)
    for a in range(0, st.count, 7):  # odd chunking on purpose
        st.add(a, st.spectra(a, min(a + 7, st.count)))
    np.testing.assert_allclose(st.result(), x, atol=1e-6)


def test_defaults_take_out_noise_breath_and_sibilance_but_not_the_voice(take) -> None:
    x = take["mix"]
    y = clean(x)
    assert y.shape == x.shape and y.dtype == np.float32 and np.isfinite(y).all()
    assert change_db(x, y, "gap") < -15  # RUÍDO 18 dB
    assert change_db(x, y, "breath") < -12  # RESPIRO 15 dB
    assert change_db(x, y, "sibilant", (5000, 11000)) < -3  # SIBILÂNCIA 4 dB
    for span in ("voice", "voice2"):
        assert abs(change_db(x, y, span)) < 0.3
    # what is left of the sung part is the voice itself (noise 45 dB down was taken out)
    assert rms_db(y - take["voice"], SPANS["voice"]) - rms_db(take["voice"], SPANS["voice"]) < -45


def test_knobs_at_zero_only_high_pass(take) -> None:
    x = take["mix"]
    y = clean(x, noise=0, breath=0, sibilance=0)
    for span in SPANS:
        assert abs(change_db(x, y, span)) < 0.2


def test_more_knob_takes_out_more(take) -> None:
    x = take["mix"]
    y = clean(x, noise=30, breath=30, sibilance=12)
    assert change_db(x, y, "gap") < -18
    assert change_db(x, y, "breath") < -25
    assert change_db(x, y, "sibilant", (5000, 11000)) < -9
    assert abs(change_db(x, y, "voice")) < 0.3


def test_listening_to_what_goes_plus_what_stays_is_the_input(take) -> None:
    x = take["mix"]
    removed = clean(x, listen=1)
    np.testing.assert_allclose(clean(x) + removed, x, atol=1e-5)
    assert rms_db(removed, SPANS["voice"]) < -45  # the voice is not in it


def test_stereo_edges_and_progress(take) -> None:
    x = np.concatenate([take["mix"], 0.5 * take["mix"]])
    seen = []
    y = VoiceClean.process(x, RATE, {}, seen.append)
    assert y.shape == x.shape and seen[-1] == 1.0 and seen == sorted(seen)
    np.testing.assert_allclose(y[1], 0.5 * y[0], atol=1e-5)  # one mask for both channels
    assert clean(np.zeros((1, 5000), np.float32)).shape == (1, 5000)  # silence
    assert np.isfinite(clean(take["mix"][:, :700])).all()  # shorter than one frame

    def cancel(value: float) -> None:
        if value > 0.5:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        VoiceClean.process(x, RATE, {}, cancel)


def test_registry_matches_the_model() -> None:
    assert set(CLEANERS) == OFFLINE_KINDS


def test_noise_that_changes_level_is_followed() -> None:
    """A phone raising its gain in a quiet passage: the noise jumps 15 dB halfway."""
    rng = np.random.default_rng(4)
    a, b = voice_take(1)["mix"], voice_take(2)["mix"]
    louder = 0.3 * 10 ** (-30 / 20) * rng.standard_normal(b.shape).astype(np.float32)
    x = np.concatenate([a, b + louder], axis=1)
    y = clean(x)
    four = 4 * RATE
    for offset in (0, four):
        span = (offset / RATE + SPANS["gap"][0], offset / RATE + SPANS["gap"][1])
        assert rms_db(y, span) - rms_db(x, span) < -12
        voice = (offset / RATE + SPANS["voice"][0], offset / RATE + SPANS["voice"][1])
        assert abs(rms_db(y, voice) - rms_db(x, voice)) < 0.5


def test_a_long_held_low_note_is_not_taken_for_noise() -> None:
    """6 s of a 59 Hz note with harmonics (longer than the noise tracker's window)."""
    t = np.arange(10 * RATE) / RATE
    note = sum(np.sin(2 * np.pi * 59 * k * t) / k for k in range(1, 12))
    note *= (t > 2) & (t < 8)
    hiss = 0.3 * 10 ** (-45 / 20) * np.random.default_rng(5).standard_normal(t.size)
    x = (0.1 * note + hiss).astype(np.float32)[None]
    y = clean(x)
    assert abs(rms_db(y, (2.5, 7.5), (100, 1000)) - rms_db(x, (2.5, 7.5), (100, 1000))) < 1.0
    assert rms_db(y, (8.5, 9.5)) - rms_db(x, (8.5, 9.5)) < -15
