"""Import any audio/video file as float32 at the project rate, cached as ``.npy``.

Sources are decoded once into ``<cache_dir>/<key>.npy`` with shape ``(channels, frames)``
(1 or 2 channels) and later opened with ``mmap``. The key comes from the file's size and
its first/last few MB, so a moved or renamed file still hits the cache.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from pedalboard.io import AudioFile
from PySide6.QtCore import QObject, QRunnable, Signal

from dawvas.audio.peaks import load_or_build_peaks
from dawvas.model.project import PROJECT_RATE

log = logging.getLogger(__name__)

CACHE_VERSION = 1  # bump when the decoded output changes
PEDALBOARD_EXTS = {".wav", ".aif", ".aiff", ".flac", ".ogg", ".mp3"}
CHUNK_SECONDS = 10
HASH_EDGE_BYTES = 4 * 1024 * 1024
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

Progress = Callable[[float], None]


class DecodeError(Exception):
    pass


class DecodeCancelled(Exception):
    """Raised from the progress callback to stop a decode (e.g. the app is closing)."""


def cache_key(path: Path, rate: int = PROJECT_RATE) -> str:
    """Content-based key: size + first and last few MB + rate + cache version."""
    size = path.stat().st_size
    h = hashlib.blake2b(digest_size=16)
    h.update(f"{CACHE_VERSION}:{rate}:{size}".encode())
    with path.open("rb") as f:
        h.update(f.read(HASH_EDGE_BYTES))
        if size > 2 * HASH_EDGE_BYTES:
            f.seek(-HASH_EDGE_BYTES, os.SEEK_END)
            h.update(f.read(HASH_EDGE_BYTES))
    return h.hexdigest()


def decode_to_cache(
    path: Path, cache_dir: Path, rate: int = PROJECT_RATE, progress: Progress | None = None
) -> np.ndarray:
    """Decodes ``path`` (or reuses the cache) and returns it memory-mapped, read-only."""
    path = Path(path)
    cache_file = Path(cache_dir) / f"{cache_key(path, rate)}.npy"
    if not cache_file.exists():
        log.debug("decoding %s -> %s", path, cache_file.name)
        data = _decode(path, rate, progress or (lambda _: None))
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        # two files with the same content decode at once to the same cache file: each job
        # writes its own temporary file, and a job that loses the race uses the winner's
        tmp = cache_file.with_name(f"{cache_file.stem}.{uuid.uuid4().hex}.tmp.npy")
        np.save(tmp, data)
        try:
            if not cache_file.exists():  # same content: never swap a file others may be opening
                os.replace(tmp, cache_file)
        except OSError:
            if not cache_file.exists():
                raise
        finally:
            tmp.unlink(missing_ok=True)
    if progress:
        progress(1.0)
    return _load(cache_file)


def _load(cache_file: Path) -> np.ndarray:
    """Windows refuses to open a file for a moment while another job's replace lands on it."""
    for _ in range(50):
        try:
            return np.load(cache_file, mmap_mode="r")
        except PermissionError:
            time.sleep(0.02)
    return np.load(cache_file, mmap_mode="r")


def _decode(path: Path, rate: int, progress: Progress) -> np.ndarray:
    data = None
    if path.suffix.lower() in PEDALBOARD_EXTS:
        try:
            data = _decode_pedalboard(path, rate, progress)
        except DecodeCancelled:
            raise
        except Exception as exc:  # unsupported codec flavour: let ffmpeg try
            log.debug("pedalboard failed on %s (%s), falling back to ffmpeg", path, exc)
    if data is None:
        data = _decode_ffmpeg(path, rate, progress)
    if data.shape[1] == 0:
        raise DecodeError(f"{path.name}: nenhum áudio encontrado")
    if data.shape[0] == 2 and np.array_equal(data[0], data[1]):
        data = data[:1]  # mono stored as stereo: keep one channel
    return np.ascontiguousarray(data, dtype=np.float32)


def _decode_pedalboard(path: Path, rate: int, progress: Progress) -> np.ndarray | None:
    with AudioFile(str(path)) as raw:
        if raw.num_channels > 2:
            return None  # ffmpeg does a proper downmix
        f = raw.resampled_to(rate)
        total = max(f.frames, 1)
        chunks, done = [], 0
        while True:
            chunk = f.read(rate * CHUNK_SECONDS)
            if chunk.shape[1] == 0:
                break
            chunks.append(chunk)
            done += chunk.shape[1]
            progress(min(done / total, 0.99))
    return np.concatenate(chunks, axis=1) if chunks else np.zeros((1, 0), np.float32)


def _ffmpeg_duration(path: Path) -> float | None:
    """Duration in seconds, parsed from ``ffmpeg -i`` (imageio-ffmpeg ships no ffprobe)."""
    result = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True,
        creationflags=_NO_WINDOW,
        check=False,
    )
    match = re.search(rb"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not match:
        return None
    h, m, s = match.groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def _decode_ffmpeg(path: Path, rate: int, progress: Progress) -> np.ndarray:
    """ffmpeg writes raw float32 to a temporary file; progress comes from its growing size.

    (Reading a pipe from Python would mean thousands of 4 KB reads, each one waiting for
    the GIL while the UI thread runs: minutes instead of seconds.)
    """
    duration = _ffmpeg_duration(path)
    expected_bytes = int((duration or 0) * rate) * 2 * 4
    with tempfile.TemporaryDirectory(prefix="dawvas-") as tmp:
        raw, err_file = Path(tmp) / "audio.f32", Path(tmp) / "ffmpeg.log"
        cmd = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-nostdin", "-v", "error", "-i", str(path),
            "-vn", "-ac", "2", "-ar", str(rate), "-f", "f32le", "-acodec", "pcm_f32le",
            "-y", str(raw),
        ]  # fmt: skip
        with err_file.open("wb") as err:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=err, creationflags=_NO_WINDOW
            )
            try:
                while True:
                    try:
                        proc.wait(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        if expected_bytes and raw.exists():
                            progress(min(raw.stat().st_size / expected_bytes, 0.99))
            finally:
                if proc.poll() is None:  # cancelled: don't leave ffmpeg running
                    proc.kill()
                    proc.wait()
        if proc.returncode != 0:
            lines = err_file.read_text(errors="replace").strip().splitlines()
            raise DecodeError(f"{path.name}: ffmpeg falhou ({lines[-1] if lines else '?'})")
        data = np.fromfile(raw, dtype=np.float32) if raw.exists() else np.zeros(0, np.float32)
    data = data[: len(data) - len(data) % 2]  # whole stereo frames only
    return data.reshape(-1, 2).T


# --- background job ----------------------------------------------------------------------


class DecodeSignals(QObject):
    """Every signal carries the job's ``tag`` so one slot can serve many jobs."""

    progress = Signal(object, float)
    finished = Signal(object, object)  # tag, (np.ndarray memory-mapped, Peaks)
    failed = Signal(object, str)


class DecodeJob(QRunnable):
    """Decodes (or reuses the cache) and builds the waveform peaks on a pool thread."""

    def __init__(self, path: Path, cache_dir: Path, rate: int = PROJECT_RATE, tag: object = None):
        super().__init__()
        self.path, self.cache_dir, self.rate, self.tag = Path(path), Path(cache_dir), rate, tag
        self.signals = DecodeSignals()
        self.cancelled = False  # set from the UI thread; checked at every progress step

    def _progress(self, value: float) -> None:
        if self.cancelled:
            raise DecodeCancelled
        self.signals.progress.emit(self.tag, value)

    def run(self) -> None:
        signals, tag = self.signals, self.tag
        try:
            data = decode_to_cache(self.path, self.cache_dir, self.rate, self._progress)
            peaks = load_or_build_peaks(data, Path(data.filename).with_suffix(".peaks.npz"))
        except DecodeCancelled:
            log.debug("decode cancelled: %s", self.path)
            return
        except Exception as exc:
            log.exception("decode failed: %s", self.path)
            if not self.cancelled:
                signals.failed.emit(tag, str(exc))
        else:
            if not self.cancelled:
                signals.finished.emit(tag, (data, peaks))
