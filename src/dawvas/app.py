"""Creates the QApplication and the main window."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from dawvas.audio.engine import AudioEngine
from dawvas.ui.main_window import MainWindow
from dawvas.ui.tosco import hand_font

log = logging.getLogger(__name__)
ICON = Path(__file__).resolve().parent / "assets" / "icon.png"


class FileOpener(QObject):
    """macOS opens a double-clicked ``.dawvas`` with a FileOpen event, not an argument."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FileOpen:
            self.window.files.open(event.file())
            return True
        return False


def run(
    argv: list[str],
    *,
    debug: bool = False,
    started_at: float | None = None,
    project: str | None = None,
) -> int:
    app = QApplication(argv)
    app.setApplicationName("Dawvas")
    app.setFont(hand_font(10))
    app.setWindowIcon(QIcon(str(ICON)))
    app.setDesktopFileName("dawvas")  # Linux: the dock icon comes from dawvas.desktop

    window = MainWindow(AudioEngine(), debug=debug)
    window.show()
    window.open_audio()
    if project:
        window.files.open(project)
    else:
        window.files.offer_untitled_recovery()
    opener = FileOpener(window)
    app.installEventFilter(opener)

    if started_at is not None:
        t0 = started_at
        QTimer.singleShot(
            0, lambda: log.debug("window ready in %.0f ms", (time.perf_counter() - t0) * 1000)
        )
    return app.exec()
