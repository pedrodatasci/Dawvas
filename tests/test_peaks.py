import numpy as np

from dawvas.audio.peaks import LEVELS, build_peaks, column_minmax, load_or_build_peaks


def data(frames: int = 100_003) -> np.ndarray:
    rng = np.random.default_rng(3)
    return rng.uniform(-1, 1, (2, frames)).astype(np.float32)


def brute(d: np.ndarray, start: int, fpp: int, columns: int) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = [], []
    for k in range(columns):
        seg = d[:, start + k * fpp : start + (k + 1) * fpp]
        lo.append(seg.min())
        hi.append(seg.max())
    return np.array(lo), np.array(hi)


def test_levels_match_brute_force() -> None:
    d = data()
    peaks = build_peaks(d)
    for spp in LEVELS:
        lo, hi = brute(d, 0, spp, -(-d.shape[1] // spp))
        np.testing.assert_array_equal(peaks.levels[spp][0], lo)
        np.testing.assert_array_equal(peaks.levels[spp][1], hi)


def test_columns_aligned_to_levels_are_exact() -> None:
    d = data()
    peaks = build_peaks(d)
    for fpp in (4, 256, 2048, 8192):  # raw, and three level-aligned zooms
        got = column_minmax(d, peaks, 4096, fpp, 10)
        want = brute(d, 4096, fpp, 10)
        np.testing.assert_array_equal(got[0], want[0])
        np.testing.assert_array_equal(got[1], want[1])


def test_columns_past_the_end_do_not_crash() -> None:
    d = data(1000)
    lo, hi = column_minmax(d, build_peaks(d), 900, 300, 5)
    assert len(lo) == 5 and len(hi) == 5
    lo, _ = column_minmax(d, build_peaks(d), 5000, 300, 5)
    assert np.all(lo == 0)


def test_peaks_are_cached(tmp_path) -> None:
    d = data(5000)
    path = tmp_path / "x.peaks.npz"
    first = load_or_build_peaks(d, path)
    assert path.exists()
    again = load_or_build_peaks(np.zeros((1, 1), np.float32), path)  # read, not rebuilt
    np.testing.assert_array_equal(first.levels[256], again.levels[256])
