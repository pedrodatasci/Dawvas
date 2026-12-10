"""Separates one clip's span into voice and instrument, in its own process:

    python -m dawvas.stems.worker <source.npy> <offset> <length> <out_dir> <models_dir>

``source.npy`` is the decoded source (channels, frames) at the project rate. Progress goes to
stdout as ``download 0.42`` / ``separate 0.42`` lines; on success ``out_dir`` holds
``STEM_FILES`` (24-bit FLAC, project rate, exactly ``length`` frames, the source's channels).

It runs at low priority, and the app tells it on stdin whether the transport is playing
(``play`` / ``stop`` lines): torch then gets 2 threads, so playback has no clicks (measured
with scripts/bench_engine.py), and all cores but two while nothing plays (~3x faster).
"""

from __future__ import annotations

import io
import logging
import os
import shutil
import sys
import threading
from collections.abc import Callable
from math import gcd
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile
from scipy import signal

from dawvas.model.project import PROJECT_RATE
from dawvas.stems import MODEL, STEM_FILES

MODEL_RATE = 44100  # what the models were trained on
HEADROOM = 0.9  # input peak kept under this (the package normalises over it)
OVERLAP_S = 2.0  # the model's chunks overlap by this much (see _seamless_chunks)
PLAYING_THREADS = 2  # more made bench_engine.py click (4: p99 93 %, max 220 % of a block)
IDLE_THREADS = max(1, (os.cpu_count() or 4) - 2)

Report = Callable[[str, float], None]


def separate(
    audio: np.ndarray,
    rate: int,
    models: Path,
    report: Report,
    model: str = MODEL,
    threads: Threads | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """(voice, instrument), each shaped like ``audio`` (channels, frames) at ``rate``.
    ``threads`` is read before every layer of the network (it may change while it runs)."""
    _report_progress(report)
    from audio_separator.separator import Separator

    separator = Separator(
        log_level=logging.WARNING,
        model_file_dir=str(models),
        sample_rate=MODEL_RATE,
        normalization_threshold=1.0,  # the most it allows: nothing under full scale is touched
    )
    _seamless_chunks()
    report("download", 0.0)
    separator.load_model(model)
    threads = threads or Threads()
    for module in separator.model_instance.model_run.modules():
        module.register_forward_pre_hook(threads.apply)  # on the inference thread itself
    threads.apply()
    report("separate", 0.0)
    # the package scales anything over full scale down: keep under it, scale back after
    scale = max(1.0, float(np.abs(audio).max()) / HEADROOM)
    stems = separator.separate_numpy(np.ascontiguousarray(audio.T / scale, np.float32), rate)
    voice = next(v for k, v in stems.items() if k.lower() == "vocals")
    voice = _back(voice, audio, rate) * np.float32(scale)
    return voice, audio - voice  # the two always add up to the original


class _HannInsteadOfHamming:
    """``scipy.signal`` as the package's Roformer code sees it; its one use there is the
    window that weighs the chunks where they overlap. Hamming is still 0.08 at its edges, so
    a chunk would step in instead of fading in; Hann goes to 0."""

    def __getattr__(self, name: str):
        return getattr(signal, name)

    class windows:  # scipy's name
        hamming = staticmethod(signal.windows.hann)


def _seamless_chunks() -> None:
    """The model runs on 11 s chunks, and its config asks for no overlap: the chunks were
    laid end to end, two separate guesses of the voice meeting at one sample, and the voice
    clicked there (Polly kurt: at 22, 33 and 44 s, up to 79x the local level). Now they
    overlap by OVERLAP_S and fade from one to the next (1 chunk more per ~50 s, not the
    8x of the package's own overlap)."""
    from audio_separator.separator.architectures import mdxc_separator

    cls = mdxc_separator.MDXCSeparator
    if getattr(cls, "_dawvas_seamless", False):
        return
    plain = cls._roformer_chunk_starts
    overlap = int(OVERLAP_S * MODEL_RATE)

    def starts(audio_length: int, chunk_size: int, step: int) -> list[int]:
        return plain(audio_length, chunk_size, min(step, max(chunk_size - overlap, 1)))

    cls._roformer_chunk_starts = staticmethod(starts)
    cls._dawvas_seamless = True
    mdxc_separator.signal = _HannInsteadOfHamming()


def _back(stem: np.ndarray, like: np.ndarray, rate: int) -> np.ndarray:
    """(frames, 2) at the model rate -> shaped like ``like`` at ``rate``."""
    g = gcd(rate, MODEL_RATE)
    x = signal.resample_poly(stem.astype(np.float64), rate // g, MODEL_RATE // g, axis=0).T
    if like.shape[0] == 1:
        x = x.mean(axis=0, keepdims=True)
    out = np.zeros(like.shape, np.float32)
    n = min(out.shape[1], x.shape[1])
    out[:, :n] = x[:, :n]
    return out


class Threads:
    """How many cores torch may use. torch's setting belongs to the thread that does the
    work, so ``apply`` runs there (before each layer); ``wanted`` may be set from anywhere."""

    def __init__(self, wanted: int = IDLE_THREADS) -> None:
        self.wanted, self._applied = wanted, 0

    def apply(self, *_) -> None:
        if self.wanted != self._applied:
            import torch

            torch.set_num_threads(self.wanted)
            self._applied = self.wanted

    def follow(self, lines) -> None:
        """Reads ``play`` / ``stop`` lines (the app's transport) in a background thread."""

        def read() -> None:
            for line in lines:
                if line.strip() in ("play", "stop"):
                    self.wanted = PLAYING_THREADS if line.strip() == "play" else IDLE_THREADS

        threading.Thread(target=read, daemon=True).start()


def _report_progress(report: Report) -> None:
    """The package shows tqdm bars (model download, chunks): turn them into ``report``."""
    from audio_separator.separator import separator as main_module
    from audio_separator.separator.architectures import mdxc_separator
    from tqdm import tqdm

    def bar(phase: str) -> type:
        class Bar(tqdm):
            def __init__(self, *args, **kwargs) -> None:
                kwargs.update(file=io.StringIO(), mininterval=0)
                super().__init__(*args, **kwargs)
                self._told = -1.0

            def update(self, n: float | None = 1) -> bool | None:
                done = super().update(n)
                if self.total and self.n / self.total >= self._told + 0.01:
                    self._told = self.n / self.total
                    report(phase, min(self._told, 1.0))
                return done

        return Bar

    main_module.tqdm = bar("download")
    mdxc_separator.tqdm = bar("separate")  # the Roformer's chunks


def _lower_priority() -> None:
    if sys.platform == "win32":
        import ctypes

        BELOW_NORMAL = 0x4000
        kernel32 = ctypes.windll.kernel32
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL)
    else:
        os.nice(10)


def _print_report(phase: str, value: float) -> None:
    print(f"{phase} {value:.3f}", flush=True)


def main(argv: list[str]) -> int:
    source, offset, length, out, models = argv
    offset, length, out = int(offset), int(length), Path(out)
    _lower_priority()
    audio = np.array(np.load(source, mmap_mode="r")[:, offset : offset + length], np.float32)
    threads = Threads()
    threads.follow(sys.stdin)
    voice, instrument = separate(audio, PROJECT_RATE, Path(models), _print_report, threads=threads)
    tmp = out.with_suffix(".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for name, stem in zip(STEM_FILES, (voice, instrument), strict=True):
        with AudioFile(str(tmp / name), "w", PROJECT_RATE, stem.shape[0], bit_depth=24) as f:
            f.write(stem)
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)  # all or nothing: a cancelled run leaves no half result
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
