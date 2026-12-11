"""The pedalboard at the bottom of the window: the selected track's pedals, side by side.

"+" adds a pedal, dragging one sideways reorders, right click removes or saves/loads presets.
The EQ 8 (its curve) and MÉDICO & MONSTRO (two footswitches) are wide pedals of their own.
Offline pedals (LIMPA VOZ, AFINADOR) sit first and do not move. Every change is a model
command sent through ``edit``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dawvas.fx.chain import default_params, pedal_class
from dawvas.model.commands import set_param
from dawvas.model.pedals import (
    MAX_PEDALS,
    RemovePedal,
    add_pedal,
    can_add,
    move_pedal,
    set_pedal_params,
)
from dawvas.model.project import FxSlot, Track
from dawvas.ui.pedals.eq import EqWidget
from dawvas.ui.pedals.pedal import SIZE, PedalWidget
from dawvas.ui.pedals.presets import PRESETS_DIR, list_presets, load_preset, save_preset
from dawvas.ui.pedals.twin import TwinDriveWidget
from dawvas.ui.tosco import Paint, hand_font

NAMES = {
    "eq": "EQ 8 (equalizador de 8 bandas)",
    "compressor": "Espremedor (compressor estilo Dyna Comp)",
    "drive": "Drive (simples)",
    "twin_drive": "Médico & Monstro (overdrive + distorção, estilo Jekyll & Hyde)",
    "delay": "Eco digital (delay estilo DD-5)",
    "reverb": "Reverb (Cálice: salão, placa, mola)",
}
OFFLINE_NAMES = {  # processed in the background, at the front of the chain
    "voice_clean": "Limpa voz (ruído, respiração, sibilância)",
    "guitar_clean": "Limpa violão (ruído, rangido, zumbido)",
    "tuner": "Afinador de voz (puxa para as notas do tom)",
}
GAP = 10
WIDGETS = {"eq": EqWidget, "twin_drive": TwinDriveWidget}  # pedals with a body of their own


class _Board(QWidget):
    """The row of pedals; draws the drop line while one is being dragged."""

    def __init__(self) -> None:
        super().__init__()
        self.drop_x: int | None = None

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.fillRect(event.rect(), Paint.SILVER)
        if self.drop_x is not None:
            p.fillRect(self.drop_x - 2, 4, 4, self.height() - 8, Paint.RED)


class PedalRack(QWidget):
    edit = Signal(object)  # a model command
    detect_key = Signal(object, object)  # track, the tuner's slot: find its key in the voice
    open_tuner = Signal(object, object)  # track, the tuner's slot: show its notes

    def __init__(self, presets_dir: Path = PRESETS_DIR, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.presets_dir = presets_dir
        self.track: Track | None = None
        self.pedals: list[PedalWidget] = []
        self.title = QLabel()
        self.title.setFont(hand_font(11, bold=True))
        self.add_button = QToolButton()
        self.add_button.setText("+ pedal")
        self.add_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.add_button)
        for kind, name in NAMES.items():
            menu.addAction(name, lambda k=kind: self._add(k))
        menu.addSeparator()
        self.offline_actions = {
            kind: menu.addAction(name, lambda k=kind: self._add(k))
            for kind, name in OFFLINE_NAMES.items()
        }
        self.add_button.setMenu(menu)

        self.board = _Board()
        self.row = QHBoxLayout(self.board)
        self.row.setContentsMargins(GAP, GAP, GAP, GAP)
        self.row.setSpacing(GAP)
        self.row.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(self.board)
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(SIZE.height() + 2 * GAP + 20)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        top = QHBoxLayout()
        top.addWidget(self.title)
        top.addStretch()
        top.addWidget(self.add_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addLayout(top)
        layout.addWidget(scroll)
        self.show_track(None)

    # --- model -> widgets ---------------------------------------------------------------------

    def show_track(self, track: Track | None) -> None:
        self.track = track
        self.sync()

    def sync(self) -> None:
        """After any change: rebuilds when the chain changed, else just updates values."""
        track = self.track
        slots = list(track.fx) if track else []
        if [p.slot for p in self.pedals] != slots:
            for pedal in self.pedals:
                pedal.hide()  # gone now, not when the event loop gets to it
                pedal.deleteLater()
            self.pedals = []
            for i, slot in enumerate(slots):
                effect = pedal_class(slot.kind)
                if effect is not None:
                    widget = WIDGETS.get(slot.kind, PedalWidget)
                    self._place(widget(slot, effect, seed=900 + 37 * i), i)
        for pedal in self.pedals:
            pedal.sync()
        if track is None:
            self.title.setText("Pedais: selecione uma track (clique no nome dela)")
        elif track.frozen is not None:
            self.title.setText(
                f"“{track.name}” está congelada: os pedais estão guardados "
                "(Track → Descongelar para mexer)"
            )
        else:
            self.title.setText(f"Pedais de “{track.name}” ({len(slots)}/{MAX_PEDALS})")
        frozen = track is not None and track.frozen is not None
        self.add_button.setEnabled(track is not None and not frozen and len(slots) < MAX_PEDALS)
        for kind, action in self.offline_actions.items():  # one cleaner and one tuner
            action.setEnabled(track is not None and not frozen and can_add(track, kind))

    def show_busy(self, busy: Callable[[FxSlot], float | None]) -> None:
        for pedal in self.pedals:
            pedal.set_busy(busy(pedal.slot))

    def _place(self, pedal: PedalWidget, index: int) -> None:
        pedal.params_changed.connect(self._turned)
        pedal.bypass_clicked.connect(lambda s: self.edit.emit(set_param(s, "bypass", not s.bypass)))
        pedal.dragged.connect(self._dragging)
        pedal.dropped.connect(self._dropped)
        if pedal.slot.kind == "tuner":
            pedal.opened.connect(lambda s: self.open_tuner.emit(self.track, s))
        pedal.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        pedal.customContextMenuRequested.connect(lambda pos, p=pedal: self._menu(p, pos))
        self.row.insertWidget(index, pedal)
        self.pedals.append(pedal)

    # --- edits --------------------------------------------------------------------------------

    def _add(self, kind: str) -> None:
        if self.track is None:
            return
        if (command := add_pedal(self.track, kind, default_params(kind))) is not None:
            self.edit.emit(command)
            if kind == "tuner":
                self.detect_key.emit(self.track, command.slot)
                self.open_tuner.emit(self.track, command.slot)

    def _turned(self, slot: FxSlot, values: dict) -> None:
        if (command := set_pedal_params(slot, values)) is not None:
            self.edit.emit(command)

    def _index_at(self, global_pos: QPoint) -> tuple[int, int]:
        """Where a dragged pedal would land: (index, x of the drop line in the board)."""
        x = self.board.mapFromGlobal(global_pos).x()
        centers = [p.geometry().center().x() for p in self.pedals]
        index = sum(1 for c in centers if c < x)
        if index < len(self.pedals):
            line = self.pedals[index].geometry().left() - GAP // 2
        else:
            line = self.pedals[-1].geometry().right() + GAP // 2
        return index, line

    def _dragging(self, pedal: PedalWidget, global_pos: QPoint) -> None:
        self.board.drop_x = self._index_at(global_pos)[1]
        self.board.update()

    def _dropped(self, pedal: PedalWidget, global_pos: QPoint) -> None:
        self.board.drop_x = None
        self.board.update()
        index = self._index_at(global_pos)[0]
        old = self.pedals.index(pedal)
        new = index - 1 if index > old else index  # the gap it leaves closes
        if self.track is not None and (command := move_pedal(self.track, pedal.slot, new)):
            self.edit.emit(command)

    def _menu(self, pedal: PedalWidget, pos: QPoint) -> None:
        slot, kind = pedal.slot, pedal.slot.kind
        menu = QMenu(self)
        pedal.menu_items(menu, pos)
        if kind == "tuner":
            track = self.track
            menu.addAction("Abrir o editor de notas...", lambda: self.open_tuner.emit(track, slot))
            menu.addAction("Detectar tom e afinação", lambda: self.detect_key.emit(track, slot))
            menu.addSeparator()
        menu.addAction("Remover pedal", lambda: self.edit.emit(RemovePedal(self.track, slot)))
        menu.addSeparator()
        menu.addAction("Salvar preset...", lambda: self._save_preset(slot))
        load = menu.addMenu("Carregar preset")
        names = list_presets(kind, self.presets_dir)
        load.setEnabled(bool(names))
        for name in names:
            load.addAction(name, lambda n=name: self._load_preset(slot, n))
        menu.exec(pedal.mapToGlobal(pos))

    def _save_preset(self, slot: FxSlot) -> None:
        name, ok = QInputDialog.getText(self, "Salvar preset", "Nome do preset:")
        if ok and name.strip():
            save_preset(slot.kind, name.strip(), dict(slot.params), self.presets_dir)

    def _load_preset(self, slot: FxSlot, name: str) -> None:
        try:
            values = load_preset(slot.kind, name, self.presets_dir)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Preset", f"Não deu para carregar “{name}”:\n{exc}")
            return
        command = set_pedal_params(slot, values, f"Preset “{name}”")
        if command is not None:
            self.edit.emit(command)
