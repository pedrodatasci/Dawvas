"""Preferences dialog (audio output and buffer size) and where they are saved."""

from __future__ import annotations

import sounddevice as sd
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QMainWindow,
    QMessageBox,
    QWidget,
)

from dawvas.audio import devices
from dawvas.audio.devices import OutputDevice
from dawvas.audio.engine import BLOCKSIZES, DEFAULT_BLOCKSIZE, AudioEngine


def _settings() -> QSettings:
    return QSettings("Dawvas", "Dawvas")


def load_audio_prefs() -> tuple[OutputDevice | None, int]:
    s = _settings()
    device = devices.find_output(s.value("audio/hostapi"), s.value("audio/device"))
    blocksize = int(s.value("audio/blocksize", DEFAULT_BLOCKSIZE))
    return device, blocksize if blocksize in BLOCKSIZES else DEFAULT_BLOCKSIZE


def save_audio_prefs(device: OutputDevice | None, blocksize: int) -> None:
    s = _settings()
    s.setValue("audio/hostapi", device.hostapi if device else "")
    s.setValue("audio/device", device.name if device else "")
    s.setValue("audio/blocksize", blocksize)


class PreferencesDialog(QDialog):
    def __init__(self, engine: AudioEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferências")
        self.setMinimumWidth(460)
        self._engine = engine

        self.hostapi = QComboBox()
        self.device = QComboBox()
        self.blocksize = QComboBox()
        for name in devices.hostapi_names():
            if devices.output_devices(name):
                self.hostapi.addItem(name)
        for size in BLOCKSIZES:
            self.blocksize.addItem(f"{size} amostras ({size / engine.rate * 1000:.0f} ms)", size)

        current = engine.device
        self.hostapi.setCurrentText(current.hostapi if current else devices.default_hostapi())
        self._fill_devices()
        if current:
            self.device.setCurrentText(current.name)
        self.blocksize.setCurrentIndex(max(0, self.blocksize.findData(engine.blocksize)))
        self.hostapi.currentTextChanged.connect(self._fill_devices)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout(self)
        form.addRow("Sistema de áudio:", self.hostapi)
        form.addRow("Saída:", self.device)
        form.addRow("Buffer:", self.blocksize)
        form.addRow(buttons)

    def _fill_devices(self) -> None:
        self.device.clear()
        for device in devices.output_devices(self.hostapi.currentText()):
            self.device.addItem(device.name, device)

    def chosen(self) -> tuple[OutputDevice | None, int]:
        return self.device.currentData(), int(self.blocksize.currentData())


def change_output(window: QMainWindow, engine: AudioEngine) -> None:
    """Shows the dialog and reopens the stream; falls back to the old device on failure."""
    dialog = PreferencesDialog(engine, window)
    if not dialog.exec():
        return
    previous = (engine.device, engine.blocksize)
    device, blocksize = dialog.chosen()
    try:
        engine.open(device, blocksize)
    except (sd.PortAudioError, ValueError) as exc:
        QMessageBox.warning(window, "Preferências", f"Não deu para abrir esse dispositivo:\n{exc}")
        try:
            engine.open(*previous)
        except (sd.PortAudioError, ValueError):
            window.statusBar().showMessage("Sem saída de áudio")
        return
    save_audio_prefs(device, blocksize)
    window.statusBar().showMessage(f"Saída: {device.name if device else 'padrão'}", 4000)
