import numpy as np
import pytest
from scipy.signal import butter, ellip, sosfilt

from dawvas.fx.filters import filt, prepare, state


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_same_as_scipy_in_blocks(dtype) -> None:
    sos = prepare(ellip(8, 0.1, 80, 0.4, output="sos"), dtype)
    x = np.random.default_rng(0).standard_normal((2, 5000)).astype(dtype)
    whole = sosfilt(sos, x, axis=1)
    z = state(sos)
    parts = np.concatenate([filt(sos, x[:, a : a + 777], z) for a in range(0, 5000, 777)], axis=1)
    assert parts.dtype == dtype
    assert np.allclose(parts, whole, atol=1e-5 if dtype == np.float32 else 1e-12)


def test_a_mono_block_moves_both_channels_state() -> None:
    """A mono take that turns stereo (the next clip): the right channel carries on exactly
    as if it had been filtered all along."""
    sos = prepare(butter(2, 300, fs=48000, output="sos"))
    left = np.random.default_rng(1).standard_normal(4000)
    stereo = np.stack([left, left])
    stereo[:, 2000:] = np.random.default_rng(2).standard_normal((2, 2000))
    z = state(sos)
    first = filt(sos, stereo[:1, :2000], z)  # the mono path: one row
    second = filt(sos, stereo[:, 2000:], z)
    expected = sosfilt(sos, stereo, axis=1)
    assert np.allclose(first[0], expected[0, :2000])
    assert np.allclose(second, expected[:, 2000:], atol=1e-12)
