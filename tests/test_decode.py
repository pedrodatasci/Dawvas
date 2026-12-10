import subprocess

import imageio_ffmpeg
import numpy as np
import pytest
from pedalboard.io import AudioFile

from dawvas.audio.decode import DecodeError, cache_key, decode_to_cache


def write_wav(path, data: np.ndarray, rate: int) -> None:
    with AudioFile(str(path), "w", rate, data.shape[0]) as f:
        f.write(data)


def sine(rate: int, seconds: float, channels: int, freq: float = 440.0) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / rate
    return np.tile(0.5 * np.sin(2 * np.pi * freq * t), (channels, 1)).astype(np.float32)


def test_wav_is_resampled_and_cached(tmp_path) -> None:
    src = tmp_path / "a.wav"
    write_wav(src, sine(44100, 1.0, 2) * np.array([[1.0], [0.5]], np.float32), 44100)
    cache = tmp_path / "cache"
    progress = []
    data = decode_to_cache(src, cache, 48000, progress.append)
    assert data.dtype == np.float32 and data.shape[0] == 2
    assert abs(data.shape[1] - 48000) <= 2
    assert progress[-1] == 1.0
    assert (cache / f"{cache_key(src, 48000)}.npy").exists()
    assert isinstance(data, np.memmap)


def test_identical_channels_are_stored_mono(tmp_path) -> None:
    src = tmp_path / "m.wav"
    write_wav(src, sine(48000, 0.5, 2), 48000)
    data = decode_to_cache(src, tmp_path / "cache", 48000)
    assert data.shape == (1, 24000)


def test_second_decode_hits_the_cache(tmp_path) -> None:
    src = tmp_path / "a.wav"
    write_wav(src, sine(48000, 0.5, 1), 48000)
    cache = tmp_path / "cache"
    decode_to_cache(src, cache)
    src.rename(tmp_path / "moved.wav")  # same content, new name: same key
    files = list(cache.iterdir())
    decode_to_cache(tmp_path / "moved.wav", cache)
    assert list(cache.iterdir()) == files


def test_video_container_goes_through_ffmpeg(tmp_path) -> None:
    wav = tmp_path / "in.wav"
    write_wav(wav, sine(44100, 1.0, 1), 44100)
    mp4 = tmp_path / "clip.mp4"
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(wav), "-c:a", "aac", str(mp4)],
        check=True,
    )
    data = decode_to_cache(mp4, tmp_path / "cache", 48000)
    assert data.shape[0] == 1  # mono survives the ffmpeg stereo downmix
    assert abs(data.shape[1] - 48000) < 2048  # aac adds a little padding
    assert 0.3 < np.abs(data).max() < 0.7


def test_garbage_file_fails_cleanly(tmp_path) -> None:
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"not audio at all" * 100)
    with pytest.raises(DecodeError):
        decode_to_cache(bad, tmp_path / "cache")


def test_decode_can_be_cancelled(tmp_path) -> None:
    from dawvas.audio.decode import DecodeCancelled

    src = tmp_path / "long.wav"
    write_wav(src, sine(48000, 30.0, 2) * np.array([[1.0], [0.5]], np.float32), 48000)

    def cancel(_: float) -> None:
        raise DecodeCancelled

    with pytest.raises(DecodeCancelled):
        decode_to_cache(src, tmp_path / "cache", 48000, cancel)
    assert not (tmp_path / "cache").exists()  # nothing half-written is left behind


def test_identical_files_decoded_at_once_share_the_cache(tmp_path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    data = sine(48000, 2.0, 2) * np.array([[1.0], [0.5]], np.float32)  # not mono
    paths = [tmp_path / f"copy{i}.wav" for i in range(8)]  # same content: same cache file
    for path in paths:
        write_wav(path, data, 48000)
    cache = tmp_path / "cache"
    with ThreadPoolExecutor(len(paths)) as pool:
        results = list(pool.map(lambda p: decode_to_cache(p, cache, 48000), paths))
    assert all(r.shape == data.shape for r in results)
    assert [f.name for f in cache.iterdir()] == [f"{cache_key(paths[0], 48000)}.npy"]
