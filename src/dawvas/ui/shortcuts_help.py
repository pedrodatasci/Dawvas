"""F1: the shortcuts, written out from ``ui/shortcuts.py`` (so the list can't go stale)."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from dawvas.ui import shortcuts
from dawvas.ui.tosco import hand_font

KEY_NAMES = {"Space": "Espaço", "Delete": "Delete", "Home": "Home"}


def key_text(key: str) -> str:
    """How a shortcut reads on a Brazilian keyboard (Ctrl stays Ctrl)."""
    if key in KEY_NAMES:
        return KEY_NAMES[key]
    if " " in key:  # a mouse gesture, already written out
        return key
    native = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
    return native or key


def sheet_html() -> str:
    rows = []
    for title, entries in shortcuts.SHEET:
        rows.append(f"<tr><td colspan=2><br><b>{escape(title)}</b></td></tr>")
        for key, action in entries:
            rows.append(
                f"<tr><td style='padding-right:18px'><b>{escape(key_text(key))}</b></td>"
                f"<td>{escape(action)}</td></tr>"
            )
    return f"<table>{''.join(rows)}</table>"


class ShortcutsDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Atalhos")
        label = QLabel(sheet_html())
        label.setFont(hand_font(11))
        label.setTextFormat(Qt.TextFormat.RichText)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Fechar")
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(buttons)
