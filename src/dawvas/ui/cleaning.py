"""Runs the tracks' offline pedals (LIMPA VOZ, AFINADOR...) in the background and keeps
their results.

A track's offline pedals are stages: the cleaner, then the tuner on the cleaned voice. Each
stage's output is cached on disk as ``<cache>/clean/<name>.npy`` (name = the previous stage's
name, or the source's content, + pedal + version + knob values), so reopening a project,
going back to earlier knob values, or turning only the tuner's knobs skips what is done.
While new values are being processed the previous result keeps playing. One worker thread
only: the audio callback needs the rest of the CPU.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections import ChainMap
from collections.abc import Mapping
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from dawvas.audio.peaks import Peaks, load_or_build_peaks
from dawvas.clean import CLEANERS
from dawvas.model.pedals import offline_of
from dawvas.model.project import FxSlot, Project, Track

log = logging.getLogger(__name__)

DEBOUNCE_MS = 400  # turning a knob starts one job, after it stops moving
CACHE_LIMIT = 2 * 1024**3  # oldest cleaned files go beyond this

Key = tuple[FxSlot, str]  # (the track's first offline pedal at work, source id)
Plan = list[tuple[type, dict[str, float]]]  # (pedal class, knob values) per stage


class _Cancelled(Exception):
    pass


class _Signals(QObject):
    progress = Signal(object, float)  # job, 0..1
    finished = Signal(object, object)  # job, (array, Peaks)
    failed = Signal(object, str)


class CleanJob(QRunnable):
    def __init__(self, key: Key, names: list[str], source: np.ndarray, plan: Plan, rate, folder):
        super().__init__()
        self.key, self.names, self.source = key, names, source
        self.name = names[-1]  # the final stage's: what the track plays
        self.plan, self.rate, self.folder = plan, rate, folder
        self.signals = _Signals()
        self.cancelled = False
        self._span = (0.0, 1.0)  # the part of the whole job the current stage is

    def _progress(self, value: float) -> None:
        if self.cancelled:
            raise _Cancelled
        a, b = self._span
        self.signals.progress.emit(self, a + (b - a) * value)

    def run(self) -> None:
        files = [self.folder / f"{name}.npy" for name in self.names]
        try:
            done = max((i for i, f in enumerate(files) if f.exists()), default=-1)
            data = self.source if done < 0 else np.load(files[done], mmap_mode="r")
            if done >= 0:
                os.utime(files[done])  # recently used: pruned last
            todo = len(files) - done - 1
            for k, i in enumerate(range(done + 1, len(files))):
                self._span = (k / todo, (k + 1) / todo)
                cls, params = self.plan[i]
                data = cls.process(np.asarray(data), self.rate, params, self._progress)
                self.folder.mkdir(parents=True, exist_ok=True)
                tmp = files[i].with_suffix(".tmp.npy")
                np.save(tmp, data)
                os.replace(tmp, files[i])
                prune(self.folder, CACHE_LIMIT)
            peaks = load_or_build_peaks(data, files[-1].with_suffix(".peaks.npz"))
        except _Cancelled:
            return
        except Exception as exc:
            log.exception("cleaning failed")
            if not self.cancelled:
                self.signals.failed.emit(self, str(exc))
        else:
            if not self.cancelled:
                self.signals.finished.emit(self, (data, peaks))


def prune(folder: Path, limit: int) -> None:
    """Deletes the least recently used results beyond ``limit`` bytes (files still open
    elsewhere are skipped)."""
    files = sorted(folder.glob("*.npy"), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files)
    for f in files:
        if total <= limit:
            break
        size = f.stat().st_size
        try:
            f.unlink()
            f.with_suffix(".peaks.npz").unlink(missing_ok=True)
            total -= size
        except OSError:
            pass


class CleanPool(QObject):
    ready = Signal()  # a result arrived: rebuild what plays
    progress = Signal()  # some cleaner's progress changed
    failed = Signal(str)

    def __init__(self, cache_dir: Path, rate: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.folder, self.rate = Path(cache_dir) / "clean", rate
        self.results: dict[Key, tuple[str, np.ndarray, Peaks]] = {}
        self._jobs: dict[Key, CleanJob] = {}
        self._pending: dict[Key, tuple] = {}
        self._progress: dict[Key, float] = {}
        self._stages: dict[Key, tuple[FxSlot, ...]] = {}  # the pedals each key runs
        self._wanted: dict[Key, tuple] = {}  # (stage names, source, plan) per key
        self._names: dict[int, tuple[np.ndarray, str]] = {}
        self._threads = QThreadPool(self)
        self._threads.setMaxThreadCount(1)
        self._timer = QTimer(self, singleShot=True, interval=DEBOUNCE_MS)
        self._timer.timeout.connect(self._start)

    # --- what should be cleaned --------------------------------------------------------------

    def update(self, project: Project, arrays: Mapping[str, np.ndarray]) -> None:
        """After every edit: starts what changed, drops what is no longer needed."""
        live = {id(a) for a in arrays.values()}
        self._names = {k: v for k, v in self._names.items() if k in live}
        wanted: dict[Key, tuple] = {}
        self._stages = {}
        for track in project.tracks:
            stages = working(track)
            if not stages:
                continue
            plan = [(CLEANERS[s.kind], {k: float(v) for k, v in sorted(s.params.items())})
                    for s in stages]  # fmt: skip
            for sid in {c.source_id for c in track.clips if c.source_id in arrays}:
                mine = [(c, _for_source(c, p, sid)) for c, p in plan]
                names = self._chain_names(arrays[sid], mine)
                wanted[(stages[0], sid)] = (names, arrays[sid], mine)
                self._stages[(stages[0], sid)] = tuple(stages)
        self._wanted = wanted
        for key in [k for k in self.results if k not in wanted]:
            del self.results[key]
        for key, job in list(self._jobs.items()):
            if key not in wanted or wanted[key][0][-1] != job.name:
                job.cancelled = True
                del self._jobs[key]
        self._pending = {
            key: w
            for key, w in wanted.items()
            if self.results.get(key, ("",))[0] != w[0][-1] and key not in self._jobs
        }
        self._progress = {k: v for k, v in self._progress.items() if k in self._jobs}
        self._progress.update(dict.fromkeys(self._pending, 0.0))
        if self._pending:
            self._timer.start()
        self.progress.emit()

    def _chain_names(self, source: np.ndarray, plan: Plan) -> list[str]:
        """Each stage's cache name: the previous one's (first: the source's content) + the
        pedal, its version, the rate and the knob values."""
        base = self._names.get(id(source))
        if base is None or base[0] is not source:
            filename = getattr(source, "filename", None)
            if filename:
                content = Path(filename).stem  # the decode cache key already
            else:
                content = hashlib.blake2b(np.ascontiguousarray(source).tobytes()).hexdigest()
            base = self._names[id(source)] = (source, content)
        names, previous = [], base[1]
        for cls, params in plan:
            text = f"{previous}:{cls.kind}:{cls.VERSION}:{self.rate}:{sorted(params.items())}"
            previous = hashlib.blake2b(text.encode(), digest_size=16).hexdigest()
            names.append(previous)
        return names

    def _start(self) -> None:
        for key, (names, source, plan) in self._pending.items():
            job = CleanJob(key, names, source, plan, self.rate, self.folder)
            job.signals.progress.connect(self._on_progress)
            job.signals.finished.connect(self._on_finished)
            job.signals.failed.connect(self._on_failed)
            self._jobs[key] = job
            self._threads.start(job)
        self._pending = {}

    # --- results -----------------------------------------------------------------------------

    def sources_for(self, track: Track, arrays: Mapping[str, np.ndarray]) -> Mapping:
        """What ``track`` plays: its processed copies where ready, the originals elsewhere."""
        stages = working(track)
        if not stages:
            return arrays
        mine = {sid: r[1] for (s, sid), r in self.results.items() if s is stages[0]}
        return ChainMap(mine, arrays) if mine else arrays

    def waveform(self, track: Track, source_id: str) -> tuple[np.ndarray, Peaks] | None:
        stages = working(track)
        result = self.results.get((stages[0], source_id)) if stages else None
        return (result[1], result[2]) if result else None

    def stage_input(self, slot: FxSlot, source_id: str) -> np.ndarray | None:
        """What ``slot`` gets for ``source_id`` (the previous stage's output, or the source):
        what the tuner's editor analyses. None while the previous stage is not done."""
        for key, stages in self._stages.items():
            if key[1] == source_id and slot in stages:
                names, source, _ = self._wanted[key]
                index = stages.index(slot)
                if index == 0:
                    return source
                file = self.folder / f"{names[index - 1]}.npy"
                return np.load(file, mmap_mode="r") if file.exists() else None
        return None

    def busy(self, slot: FxSlot) -> float | None:
        """0..1 while ``slot`` has work waiting or running, else None."""
        values = [v for key, v in self._progress.items() if slot in self._stages.get(key, ())]
        return sum(values) / len(values) if values else None

    @property
    def working(self) -> bool:
        return bool(self._progress)

    def cancel_all(self, wait_ms: int = 10_000) -> None:
        self._timer.stop()
        self._pending = {}
        for job in self._jobs.values():
            job.cancelled = True
        self._threads.waitForDone(wait_ms)

    def _current(self, job: CleanJob) -> bool:
        return self._jobs.get(job.key) is job

    def _on_progress(self, job: CleanJob, value: float) -> None:
        if self._current(job):
            self._progress[job.key] = value
            self.progress.emit()

    def _on_finished(self, job: CleanJob, result: tuple[np.ndarray, Peaks]) -> None:
        if self._current(job):
            del self._jobs[job.key]
            self._progress.pop(job.key, None)
            self.results[job.key] = (job.name, *result)
            self.ready.emit()

    def _on_failed(self, job: CleanJob, message: str) -> None:
        if self._current(job):
            del self._jobs[job.key]
            self._progress.pop(job.key, None)
            self.progress.emit()
            self.failed.emit(message)


def _for_source(cls, params: dict[str, float], source_id: str) -> dict[str, float]:
    """A pedal's params for one source (the tuner keeps only that source's notes)."""
    pick = getattr(cls, "for_source", None)
    return dict(sorted(pick(params, source_id).items())) if pick else params


def working(track: Track) -> list[FxSlot]:
    """The track's offline pedals that are on, in order."""
    return [s for s in offline_of(track) if not s.bypass and s.kind in CLEANERS]
