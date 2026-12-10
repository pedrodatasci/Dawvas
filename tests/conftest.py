import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_surprise_dialogs(monkeypatch):
    """A message box nobody expected fails the test: offscreen, it would wait for a click forever.

    Tests that expect one patch it again themselves (their monkeypatch runs after this one)."""
    try:
        from PySide6.QtWidgets import QMessageBox
    except ImportError:
        yield
        return
    shown: list[str] = []

    def record(kind: str):
        def dialog(_parent, title, text, *_args, **_kwargs):
            shown.append(f"{kind} “{title}”: {text}")
            return QMessageBox.StandardButton.No

        return dialog

    for kind in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, kind, record(kind))
    yield
    assert not shown, f"unexpected dialog(s): {shown}"
