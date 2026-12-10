"""Decoded audio of the project's sources, loaded in the background."""

from __future__ import annotations

import itertools
import logging
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QThreadPool, Signal

from dawvas.audio.decode import DecodeJob
from dawvas.audio.peaks import Peaks
from dawvas.model.project import Source

log = logging.getLogger(__name__)


class SourcePool(QObject):
    """Starts one DecodeJob per source; slots run on the UI thread (queued signals).

    Each job is tagged ``(source id, serial)``, so a late signal from a job that was
    cancelled (another project opened, a file relinked) is recognised and ignored.
    """

    progress = Signal(str)  # source id
    loaded = Signal(str)
    failed = Signal(str, str)  # source id, message

    def __init__(self, cache_dir: Path, rate: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cache_dir, self.rate = cache_dir, rate
        self.arrays: dict[str, np.ndarray] = {}
        self.peaks: dict[str, Peaks] = {}
        self.errors: dict[str, str] = {}
        self.missing: set[str] = set()  # file not found: not decoded, clip shown in red
        self._paths: dict[str, str] = {}  # the path each source was loaded from
        self._loading: dict[str, float] = {}
        self._jobs: dict[str, DecodeJob] = {}
        self._serial = itertools.count()

    def sync(self, sources: dict[str, Source]) -> None:
        """Loads new sources and reloads relinked ones; missing files are only flagged."""
        for source in sources.values():
            if self._paths.get(source.id) == source.path:
                continue
            self._forget(source.id)
            self._paths[source.id] = source.path
            if Path(source.path).is_file():
                self.load(source)
            else:
                self.missing.add(source.id)

    def clear(self) -> None:
        """Forgets everything (another project is being opened)."""
        for source_id in list(self._paths):
            self._forget(source_id)

    def _forget(self, source_id: str) -> None:
        job = self._jobs.pop(source_id, None)
        if job is not None:
            job.cancelled = True
        for table in (self.arrays, self.peaks, self.errors, self._loading, self._paths):
            table.pop(source_id, None)
        self.missing.discard(source_id)

    def load(self, source: Source) -> None:
        if source.id in self.arrays or source.id in self._jobs:
            return
        self.errors.pop(source.id, None)
        tag = (source.id, next(self._serial))
        job = DecodeJob(Path(source.path), self.cache_dir, self.rate, tag=tag)
        job.signals.progress.connect(self._on_progress)
        job.signals.finished.connect(self._on_finished)
        job.signals.failed.connect(self._on_failed)
        self._jobs[source.id] = job
        self._loading[source.id] = 0.0
        QThreadPool.globalInstance().start(job)

    def cancel_all(self, wait_ms: int = 5000) -> None:
        """Stops running decodes (app closing) and waits so no signal outlives the UI."""
        for job in self._jobs.values():
            job.cancelled = True
        QThreadPool.globalInstance().waitForDone(wait_ms)

    def loading_progress(self, source_id: str) -> float | None:
        """0..1 while decoding, None otherwise."""
        return self._loading.get(source_id)

    def _current(self, tag: tuple[str, int]) -> str | None:
        """The source id if ``tag`` is the job still wanted for it, else None."""
        job = self._jobs.get(tag[0])
        return tag[0] if job is not None and job.tag == tag else None

    def _on_progress(self, tag: tuple[str, int], value: float) -> None:
        if (source_id := self._current(tag)) is not None:
            self._loading[source_id] = value
            self.progress.emit(source_id)

    def _on_finished(self, tag: tuple[str, int], result: tuple[np.ndarray, Peaks]) -> None:
        if (source_id := self._current(tag)) is None:
            return
        self._jobs.pop(source_id)
        self._loading.pop(source_id, None)
        self.arrays[source_id], self.peaks[source_id] = result
        self.loaded.emit(source_id)

    def _on_failed(self, tag: tuple[str, int], message: str) -> None:
        if (source_id := self._current(tag)) is None:
            return
        self._jobs.pop(source_id)
        self._loading.pop(source_id, None)
        self.errors[source_id] = message
        self.failed.emit(source_id, message)
