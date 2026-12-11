"""Main window: menus, transport and the timeline; owns the project and the undo stack."""

from __future__ import annotations

import logging
from dataclasses import fields
from pathlib import Path
from typing import Any

import sounddevice as sd
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent, QUndoStack
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from dawvas.audio.engine import AudioEngine
from dawvas.audio.snapshot import build_snapshot
from dawvas.fx.chain import EffectBank
from dawvas.model.commands import Command, set_param
from dawvas.model.project import Project, Track
from dawvas.ui.cleaning import CleanPool
from dawvas.ui.clip_actions import ClipActions
from dawvas.ui.clip_extras import ClipExtras
from dawvas.ui.drums import DrumMaker
from dawvas.ui.freezer import TrackFreezer
from dawvas.ui.menus import build_menus
from dawvas.ui.meters import feed_meters
from dawvas.ui.metronome import Metronome
from dawvas.ui.pedals.rack import PedalRack
from dawvas.ui.preferences import load_audio_prefs
from dawvas.ui.project_files import ProjectFiles
from dawvas.ui.sources import SourcePool
from dawvas.ui.stems import StemSplitter
from dawvas.ui.timeline.widget import TimelineWidget
from dawvas.ui.tracks import TrackActions
from dawvas.ui.transport import TransportBar, format_time
from dawvas.ui.tuner_editor import TunerEditors
from dawvas.ui.tuning import KeyDetector
from dawvas.ui.undo import ModelUndo

log = logging.getLogger(__name__)

# Decoded audio is shared by all projects (keyed by file content), outside project folders.
CACHE_DIR = Path.home() / ".dawvas" / "cache"
UI_FPS = 30


class MainWindow(QMainWindow):
    def __init__(self, engine: AudioEngine, *, debug: bool = False) -> None:
        super().__init__()
        self.resize(1200, 760)
        self.engine = engine
        self.undo_stack = QUndoStack(self)
        self.project = Project(rate=engine.rate)
        self.pool = SourcePool(CACHE_DIR, engine.rate, self)
        self.fx = EffectBank(engine.rate)  # the playing pedals (their state survives edits)
        self.cleaner = CleanPool(CACHE_DIR, engine.rate, self)  # LIMPA VOZ, in the background
        self.selected_track: Track | None = None
        self._ticks = 0

        self.transport = TransportBar()
        self.timeline = TimelineWidget(self.project, self.pool)
        self.transport.play_button.clicked.connect(engine.toggle)
        self.transport.home_button.clicked.connect(self.go_home)
        self.timeline.seek_requested.connect(self.seek)
        self.timeline.edit.connect(self.push)
        self.timeline.track_param.connect(lambda t, a, v: self.push(set_param(t, a, v)))
        self.timeline.loop_dragged.connect(self.set_loop_region)
        self.timeline.track_clicked.connect(self.select_track)
        self.rack = PedalRack()
        self.rack.edit.connect(self.push)
        self.keys = KeyDetector(self)  # AFINADOR: key and tuning, in the background
        self.rack.detect_key.connect(self.keys.detect)
        self.tuners = TunerEditors(self)  # AFINADOR: the notes on a piano roll
        self.rack.open_tuner.connect(self.tuners.open)
        self.timeline.canvas.waveform = self.cleaner.waveform
        self.cleaner.ready.connect(self._changed)
        self.cleaner.progress.connect(lambda: self.rack.show_busy(self.cleaner.busy))
        self.cleaner.failed.connect(lambda m: self.statusBar().showMessage(f"Limpeza falhou: {m}"))
        self.transport.bpm_changed.connect(lambda v: self.push(set_param(self.project, "bpm", v)))
        self.transport.meter_changed.connect(
            lambda v: self.push(set_param(self.project, "beats_per_bar", v))
        )
        self.clips = ClipActions(
            self, self.project, self.timeline.canvas, self.push,
            lambda: engine.heard_position, lambda s: self.files.relink(s),
        )  # fmt: skip
        self.clip_extras = ClipExtras(self)  # clip menu: normalize, reverse, rename, color
        self.stems = StemSplitter(self)  # clip menu: voice x instrument, in another process
        self.clips.menu.addSeparator()
        self.clips.menu.addAction(self.stems.action)
        self.drums = DrumMaker(self)  # clip menu: drums that follow a guitar take
        self.freezer = TrackFreezer(self)  # Track menu: render a track's pedals once
        self.tracks = TrackActions(self)  # Track menu: new, duplicate, rename, move, delete
        self.metronome = Metronome(self, engine)  # live click, never in exports
        self.clips.menu.addAction(self.drums.action)
        self.clips.menu.addMenu(self.drums.menu)
        self.pool.progress.connect(lambda _: self.timeline.canvas.update())
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.transport)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.timeline)
        split.addWidget(self.rack)
        split.setStretchFactor(0, 1)
        split.setCollapsible(0, False)
        layout.addWidget(split, 1)
        self.setCentralWidget(central)

        self.files = ProjectFiles(self)
        self.timeline.files_dropped.connect(self.files.add_files)
        build_menus(self)
        self.debug_label: QLabel | None = None
        if debug:
            self.debug_label = QLabel()
            self.statusBar().addPermanentWidget(self.debug_label)
        self._changed()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000 // UI_FPS)

    def open_audio(self) -> None:
        """Opens the saved (or default) output; the app keeps working without one."""
        device, blocksize = load_audio_prefs()
        try:
            self.engine.open(device, blocksize)
        except (sd.PortAudioError, ValueError) as exc:
            log.warning("could not open audio output: %s", exc)
            self.statusBar().showMessage(f"Sem saída de áudio: {exc}")

    # --- project -------------------------------------------------------------------------------

    def push(self, command: Command) -> None:
        """Every edit goes through here, so it can be undone."""
        self.undo_stack.push(ModelUndo(command, self.project, self._changed))

    def _changed(self) -> None:
        self.pool.sync(self.project.sources)
        self.fx.prune(self.project)
        self.cleaner.update(self.project, self.pool.arrays)
        self.engine.set_snapshot(
            build_snapshot(self.project, self.pool.arrays, self.fx, track_sources=self.sources_for)
        )
        self.transport.show_project(self.project.bpm, self.project.beats_per_bar)
        self.limiter_action.setChecked(self.project.master_limiter)
        self.metronome.sync(self.project)
        self.timeline.refresh()
        tracks = self.project.tracks
        if self.selected_track not in tracks:
            self.select_track(tracks[0] if tracks else None)
        self.rack.sync()
        self.rack.show_busy(self.cleaner.busy)

    def sources_for(self, track: Track):
        """What a track plays: the cleaned copies when it has a LIMPA VOZ."""
        return self.cleaner.sources_for(track, self.pool.arrays)

    def select_track(self, track: Track | None) -> None:
        """Its pedals go to the rack, and M/S act on it."""
        if track is not self.selected_track:
            self.selected_track = track
            self.timeline.headers.set_selected(track)
            self.rack.show_track(track)

    def toggle_selected(self, attr: str) -> None:
        """M / S keys: mute or solo the selected track."""
        if (track := self.selected_track) is not None:
            self.push(set_param(track, attr, not getattr(track, attr)))

    def replace_project(self, project: Project, ui: dict[str, Any]) -> None:
        """Opens another project in place (every widget keeps its reference to ours)."""
        self.engine.stop()
        self.pool.clear()
        self.undo_stack.clear()
        for f in fields(Project):
            setattr(self.project, f.name, getattr(project, f.name))
        self.timeline.canvas.selected = set()
        view = self.timeline.view
        view.fpp = ui.get("fpp", view.fpp)
        view.left = ui.get("left", 0.0)
        view.loop = tuple(ui["loop"]) if ui.get("loop") else None
        self.snap_action.setChecked(ui.get("snap", False))
        self.loop_action.setChecked(ui.get("loop_on", False) and view.loop is not None)
        self.set_snap(self.snap_action.isChecked())
        self.set_loop(self.loop_action.isChecked())
        self.seek(ui.get("position", 0))
        self._changed()

    def ui_state(self) -> dict[str, Any]:
        view = self.timeline.view
        return {
            "fpp": view.fpp,
            "left": view.left,
            "loop": list(view.loop) if view.loop else None,
            "loop_on": view.loop_on,
            "snap": view.snap,
            "position": self.engine.heard_position,
        }

    # --- transport -----------------------------------------------------------------------------

    def go_home(self) -> None:
        self.seek(0)

    def seek(self, frame: int) -> None:
        self.engine.seek(frame)
        self.timeline.set_position(frame)

    def set_snap(self, on: bool) -> None:
        self.timeline.view.snap = on
        self.timeline.canvas.update()

    def set_loop(self, on: bool) -> None:
        view = self.timeline.view
        if on and view.loop is None:  # first time: 4 bars from the bar under the playhead
            bar = 60.0 / self.project.bpm * self.project.beats_per_bar * self.project.rate
            start = int(self.engine.heard_position // bar * bar)
            view.loop = (start, int(start + 4 * bar))
        view.loop_on = on
        self.engine.set_loop(view.loop if on else None)
        self.timeline.ruler.update()

    def set_loop_region(self, start: int, end: int) -> None:
        """Dragging on the ruler sets the region and turns the loop on."""
        self.timeline.view.loop = (start, end)
        self.loop_action.setChecked(True)  # setChecked doesn't trigger, so apply it here
        self.set_loop(True)

    def set_limiter(self, on: bool) -> None:
        self.push(set_param(self.project, "master_limiter", on))

    def _tick(self) -> None:
        engine = self.engine
        pos = engine.heard_position
        self.timeline.set_position(pos, follow=engine.playing)
        self.stems.set_playing(engine.playing)
        self.transport.show_state(
            engine.playing,
            f"{format_time(pos, engine.rate)} / {format_time(self.project.length, engine.rate)}",
        )
        headers = self.timeline.headers.headers
        feed_meters(engine.snapshot.peaks, headers, self.transport.master, 1.0 / UI_FPS)
        self._ticks += 1
        if engine.callback_error:
            log.error("audio callback error: %s", engine.callback_error)
            self.statusBar().showMessage(f"Erro no áudio: {engine.callback_error}")
            engine.callback_error = None
        if self.debug_label is not None and self._ticks % (UI_FPS // 4) == 0:
            self.debug_label.setText(
                f"CPU do áudio: {engine.load:5.1%} (pico {engine.load_peak:4.0%})"
                f" · xruns: {engine.xruns} · buffer {engine.blocksize}"
            )

    # --- misc ----------------------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.files.maybe_save():
            event.ignore()
            return
        self._timer.stop()
        self.tuners.close_all()
        self.cleaner.cancel_all()
        self.keys.wait()
        self.stems.cancel()
        self.drums.wait()
        self.freezer.wait()
        self.pool.cancel_all()
        self.engine.close()
        super().closeEvent(event)
