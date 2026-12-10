"""New / open / save / save as, autosave and recovery, and importing audio, for the window.

Autosave goes to ``<name>.autosave.dawvas`` next to the project (or to the user folder while
the project has no name) every 2 minutes when there are unsaved changes. It is removed on a
normal save or close; if one is left (a crash), it is offered when the project is opened.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import shiboken6
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QFileDialog, QMessageBox

from dawvas.model import serialization
from dawvas.model.commands import RemoveClips, add_files, set_param
from dawvas.model.project import Project, Source
from dawvas.model.serialization import ProjectFileError
from dawvas.ui.export_dialog import run_export

if TYPE_CHECKING:
    from dawvas.ui.main_window import MainWindow

log = logging.getLogger(__name__)

AUTOSAVE_MS = 2 * 60 * 1000
SUFFIX = ".dawvas"
FILTER = "Projeto do Dawvas (*.dawvas)"
UNTITLED_AUTOSAVE = Path.home() / ".dawvas" / "sem-titulo.autosave.dawvas"
OPEN_FILTER = (
    "Áudio e vídeo (*.wav *.aif *.aiff *.flac *.ogg *.mp3 *.m4a *.aac *.opus *.wma"
    " *.mp4 *.mov *.mkv *.webm);;Todos os arquivos (*)"
)


def autosave_path(path: Path | None) -> Path:
    return path.with_name(f"{path.stem}.autosave{SUFFIX}") if path else UNTITLED_AUTOSAVE


class ProjectFiles(QObject):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.path: Path | None = None
        self.recovered = False  # loaded from an autosave: unsaved even with a clean stack
        self._autosaved_at = 0  # undo index of the last autosave
        window.undo_stack.cleanChanged.connect(self.update_title)
        window.pool.loaded.connect(self._on_loaded)
        window.pool.failed.connect(self._on_failed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.autosave)
        self._timer.start(AUTOSAVE_MS)
        self.update_title()

    @property
    def modified(self) -> bool:
        return self.recovered or not self.window.undo_stack.isClean()

    def update_title(self) -> None:
        if not shiboken6.isValid(self.window.undo_stack):  # the window is being destroyed
            return
        name = self.path.stem if self.path else "Sem título"
        self.window.setWindowTitle(f"{'*' if self.modified else ''}{name} — Dawvas")

    # --- actions -------------------------------------------------------------------------------

    def new(self) -> None:
        if self.maybe_save():
            self._adopt(Project(rate=self.window.engine.rate), {}, None)

    def open(self, path: Path | str | None = None) -> bool:
        if not self.maybe_save():
            return False
        if path is None:
            chosen, _ = QFileDialog.getOpenFileName(self.window, "Abrir projeto", "", FILTER)
            if not chosen:
                return False
            path = chosen
        path = Path(path).resolve()
        source, recovered = path, False
        auto = autosave_path(path)
        if auto.is_file() and auto.stat().st_mtime >= path.stat().st_mtime and self._ask_recover():
            source, recovered = auto, True
        try:
            project, ui = serialization.load(source)
        except ProjectFileError as exc:
            QMessageBox.warning(self.window, "Abrir projeto", f"Não deu para abrir:\n{exc}")
            return False
        self._adopt(project, ui, path, recovered)
        return True

    def offer_untitled_recovery(self) -> None:
        """At startup: a project that was never saved crashed last time."""
        if UNTITLED_AUTOSAVE.is_file() and self._ask_recover():
            try:
                project, ui = serialization.load(UNTITLED_AUTOSAVE)
            except ProjectFileError as exc:
                log.warning("could not recover %s: %s", UNTITLED_AUTOSAVE, exc)
                return
            self._adopt(project, ui, None, recovered=True)

    def save(self) -> bool:
        if self.path is None:
            return self.save_as()
        try:
            serialization.save(self.window.project, self.path, self.window.ui_state())
        except OSError as exc:
            QMessageBox.warning(self.window, "Salvar", f"Não deu para salvar:\n{exc}")
            return False
        autosave_path(self.path).unlink(missing_ok=True)
        UNTITLED_AUTOSAVE.unlink(missing_ok=True)
        self.recovered = False
        self.window.undo_stack.setClean()
        self.update_title()
        self.window.statusBar().showMessage(f"Salvo: {self.path}", 4000)
        return True

    def save_as(self) -> bool:
        start = str(self.path or Path.home() / f"projeto{SUFFIX}")
        chosen, _ = QFileDialog.getSaveFileName(self.window, "Salvar projeto", start, FILTER)
        if not chosen:
            return False
        path = Path(chosen)
        if path.suffix.lower() != SUFFIX:
            path = path.with_name(path.name + SUFFIX)
        old_auto = autosave_path(self.path)
        self.path = path.resolve()
        if self.save():
            old_auto.unlink(missing_ok=True)
            return True
        return False

    def maybe_save(self) -> bool:
        """Asks about unsaved changes; False means the user cancelled."""
        if not self.modified:
            return True
        name = self.path.name if self.path else "o projeto sem título"
        answer = QMessageBox.question(
            self.window,
            "Dawvas",
            f"Salvar as alterações em {name}?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save()
        if answer == QMessageBox.StandardButton.Discard:
            autosave_path(self.path).unlink(missing_ok=True)
            return True
        return False

    def autosave(self) -> None:
        index = self.window.undo_stack.index()
        if not self.modified or index == self._autosaved_at:
            return
        target = autosave_path(self.path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            serialization.save(self.window.project, target, self.window.ui_state())
        except OSError as exc:
            log.warning("autosave failed: %s", exc)
            return
        self._autosaved_at = index
        log.debug("autosaved to %s", target)

    # --- helpers -------------------------------------------------------------------------------

    def _ask_recover(self) -> bool:
        answer = QMessageBox.question(
            self.window,
            "Recuperar",
            "Existe uma cópia de segurança (autosave) mais nova que o projeto salvo.\n"
            "Quer recuperar o trabalho não salvo?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def _adopt(self, project: Project, ui: dict, path: Path | None, recovered: bool = False):
        self.path, self.recovered, self._autosaved_at = path, recovered, 0
        self.window.replace_project(project, ui)
        self.update_title()
        missing = len(self.window.pool.missing)
        if missing:
            self.window.statusBar().showMessage(
                f"{missing} arquivo(s) não encontrado(s): clique com o botão direito no clipe"
                " vermelho e escolha “Localizar arquivo...”"
            )

    # --- audio files ---------------------------------------------------------------------------

    def import_audio(self) -> None:
        w = self.window
        paths, _ = QFileDialog.getOpenFileNames(w, "Importar áudio", "", OPEN_FILTER)
        if paths:
            self.add_files(paths, w.engine.heard_position, len(w.project.tracks))

    def add_files(self, paths: list[str], frame: int, row: int) -> None:
        """One clip per file at ``frame``, from track ``row`` down (new tracks as needed).
        A dropped ``.dawvas`` opens that project instead."""
        projects = [p for p in paths if p.lower().endswith(SUFFIX)]
        if projects:
            self.open(projects[0])
            return
        project = self.window.project
        sources = [project.add_source(str(Path(p).resolve())) for p in paths]
        self.window.push(add_files(project, sources, frame, row))  # _changed() starts decoding

    def relink(self, source: Source) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self.window, f"Localizar {source.name}", str(Path(source.path).parent), OPEN_FILTER
        )
        if path:
            self.window.push(set_param(source, "path", str(Path(path).resolve())))

    # --- decoding and export -------------------------------------------------------------------

    def _on_loaded(self, source_id: str) -> None:
        w = self.window
        frames = w.pool.arrays[source_id].shape[1]
        w.project.sources[source_id].frames = frames
        for track in w.project.tracks:
            for clip in track.clips:
                if clip.source_id == source_id and clip.length == 0:
                    clip.length = max(0, frames - clip.source_offset)  # was unknown: not an edit
        w._changed()

    def _on_failed(self, source_id: str, message: str) -> None:
        w = self.window
        broken = [(t, c) for t in w.project.tracks for c in t.clips if c.source_id == source_id]
        if any(c.length == 0 for _, c in broken):  # a fresh import: take it back out
            w.push(RemoveClips(broken, text="Remover arquivo com erro"))
        else:
            w.timeline.canvas.update()  # an opened project keeps its (red) clips
        QMessageBox.warning(w, "Abrir áudio", f"Não foi possível abrir o arquivo:\n{message}")

    def export(self) -> None:
        w = self.window
        if w.cleaner.working:
            QMessageBox.information(
                w,
                "Exportar",
                "A limpeza ainda está processando (veja o pedal). Espere terminar.",
            )
            return
        folder = self.path.parent if self.path else Path.home()
        run_export(
            w,
            w.project,
            dict(w.pool.arrays),
            w.timeline.view.loop,
            folder,
            w.sources_for,
        )
