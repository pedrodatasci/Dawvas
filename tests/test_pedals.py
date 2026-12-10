import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from dawvas.audio.engine import AudioEngine
from dawvas.fx.chain import default_params
from dawvas.model.commands import set_param
from dawvas.model.pedals import MAX_PEDALS, RemovePedal, add_pedal, move_pedal, set_pedal_params
from dawvas.model.project import Clip, Project, Track
from dawvas.ui.pedals.presets import list_presets, load_preset, save_preset
from dawvas.ui.pedals.rack import PedalRack


def test_add_move_remove_and_undo() -> None:
    p, track = Project(), Track("guitarra")
    kinds = ["drive", "delay", "reverb"]
    added = []
    for kind in kinds:
        cmd = add_pedal(track, kind, default_params(kind))
        cmd.redo(p)
        added.append(cmd)
    assert [s.kind for s in track.fx] == kinds
    move = move_pedal(track, track.fx[2], 0)
    move.redo(p)
    assert [s.kind for s in track.fx] == ["reverb", "drive", "delay"]
    remove = RemovePedal(track, track.fx[1])
    remove.redo(p)
    remove.undo(p)
    move.undo(p)
    assert [s.kind for s in track.fx] == kinds
    assert move_pedal(track, track.fx[0], 0) is None


def test_chain_is_capped() -> None:
    track = Track("t")
    for _ in range(MAX_PEDALS):
        add_pedal(track, "drive", {}).redo(Project())
    assert add_pedal(track, "drive", {}) is None


def test_turning_a_knob_is_one_undo_step() -> None:
    track = Track("t")
    add_pedal(track, "drive", default_params("drive")).redo(Project())
    slot = track.fx[0]
    first = set_pedal_params(slot, {"drive": 0.6})
    first.redo(Project())
    second = set_pedal_params(slot, {"drive": 0.9})
    assert first.try_merge(second) and first.new == {"drive": 0.9}
    assert not first.try_merge(set_pedal_params(slot, {"tone": 2000.0}))
    first.redo(Project())
    first.undo(Project())
    assert slot.params["drive"] == 0.5
    assert set_pedal_params(slot, {"drive": 0.5}) is None


def test_presets_round_trip(tmp_path) -> None:
    save_preset("delay", 'eco "longo"', {"time": 700.0, "sync": 2.0}, tmp_path)
    assert list_presets("delay", tmp_path) == ["eco _longo_"]
    assert load_preset("delay", "eco _longo_", tmp_path) == {"time": 700.0, "sync": 2.0}
    assert list_presets("reverb", tmp_path) == []
    with pytest.raises(ValueError):
        (tmp_path / "reverb").mkdir()
        (tmp_path / "reverb" / "x.json").write_text('{"kind": "delay"}', encoding="utf-8")
        load_preset("reverb", "x", tmp_path)


def test_rack_shows_pedals_and_sends_commands(qapp, tmp_path) -> None:
    project, track = Project(), Track("voz")
    rack = PedalRack(tmp_path)
    commands = []
    rack.edit.connect(commands.append)
    rack.resize(900, 300)
    rack.show()
    rack.show_track(track)
    assert not rack.pedals and rack.add_button.isEnabled()
    for kind in ("drive", "delay", "reverb"):
        rack._add(kind)
        commands.pop().redo(project)
    rack.sync()
    assert [p.slot.kind for p in rack.pedals] == ["drive", "delay", "reverb"]

    knob = rack.pedals[0].knobs["drive"]
    QTest.mousePress(knob, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    QTest.mouseMove(knob, QPoint(20, 4))
    QTest.mouseRelease(knob, Qt.MouseButton.LeftButton, pos=QPoint(20, 4))
    assert commands and commands[-1].new["drive"] > 0.5

    footswitch = rack.pedals[2].footswitch
    QTest.mouseClick(footswitch, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    commands.pop().redo(project)
    assert track.fx[2].bypass

    rack.pedals[1].switch_button.click()
    commands.pop().redo(project)
    rack.sync()
    assert rack.pedals[1].switch_button.text() == "sync: 1/4"
    assert not rack.pedals[1].knobs["time"].isEnabled()

    # drag the reverb to the front
    reverb, drive = rack.pedals[2], rack.pedals[0]
    rack._dropped(reverb, drive.mapToGlobal(QPoint(5, 100)))
    commands.pop().redo(project)
    rack.sync()
    assert [p.slot.kind for p in rack.pedals] == ["reverb", "drive", "delay"]
    assert not rack.grab().isNull()


def test_window_selection_pedals_and_mute_key(qapp, tmp_path, monkeypatch) -> None:
    from dawvas.ui import project_files
    from dawvas.ui.main_window import MainWindow

    monkeypatch.setattr(project_files, "UNTITLED_AUTOSAVE", tmp_path / "u.autosave.dawvas")
    w = MainWindow(AudioEngine())
    w.show()
    QTest.qWaitForWindowExposed(w)
    w.project.add_source("/a.wav")
    a, b = Track("a", [Clip("s1", 0, 100)]), Track("b", [Clip("s1", 0, 100)])
    w.project.tracks += [a, b]
    w._changed()
    assert w.selected_track is a and w.rack.track is a
    QTest.mouseClick(w.timeline.headers.headers[1], Qt.MouseButton.LeftButton, pos=QPoint(60, 70))
    assert w.selected_track is b and w.timeline.headers.headers[1].selected
    w.rack._add("delay")
    assert [s.kind for s in b.fx] == ["delay"] and len(w.rack.pedals) == 1
    w.pool.arrays["s1"] = np.zeros((1, 100), np.float32)
    w._changed()
    chain = w.engine.snapshot.tracks[1].fx
    assert chain is not None and chain.effects[0].kind == "delay"
    w.push(set_param(b.fx[0], "bypass", True))
    assert w.engine.snapshot.tracks[1].fx.effects[0] is chain.effects[0]  # same live effect
    assert chain.effects[0].bypass
    QTest.keyClick(w, Qt.Key.Key_M)
    assert b.mute
    w.undo_stack.setClean()
    w.close()


def test_eq_handles_set_frequency_gain_q_and_bands(qapp, tmp_path) -> None:
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QMenu

    from dawvas.ui.pedals.eq import EqWidget, freq_of, x_of, y_of

    project, track = Project(), Track("voz")
    rack = PedalRack(tmp_path)
    commands = []
    rack.edit.connect(lambda c: (commands.append(c), c.redo(project), rack.sync()))
    rack.resize(900, 300)
    rack.show()
    rack.show_track(track)
    rack._add("eq")
    (eq,) = rack.pedals
    assert isinstance(eq, EqWidget)
    slot = eq.slot

    start = eq.handle_pos(3).toPoint()  # band 4: a bell at 600 Hz, 0 dB
    target = QPoint(round(x_of(2000.0)), round(y_of(6.0)))
    QTest.mousePress(eq, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(eq, target)
    QTest.mouseRelease(eq, Qt.MouseButton.LeftButton, pos=target)
    assert abs(slot.params["b4_freq"] - 2000) < 30 and abs(slot.params["b4_gain"] - 6) < 0.3
    assert abs(freq_of(x_of(2000.0)) - 2000.0) < 1e-6

    pos = eq.handle_pos(3)
    wheel = QWheelEvent(
        pos, eq.mapToGlobal(pos), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(eq, wheel)
    assert slot.params["b4_q"] == 1.15

    QTest.mouseClick(eq, Qt.MouseButton.LeftButton, pos=QPoint(130, 207))  # box 1: low cut on
    assert slot.params["b1_on"] == 1.0
    menu = QMenu()
    eq.menu_items(menu, eq.handle_pos(0).toPoint())
    next(a for a in menu.actions() if a.text() == "corta-graves 48").trigger()
    assert slot.params["b1_type"] == 0.0
    eq.menu_items(QMenu(), QPoint(300, 225))  # nowhere near a handle: nothing added
    assert not rack.grab().isNull()


def test_medico_e_monstro_has_a_footswitch_per_side(qapp, tmp_path) -> None:
    from dawvas.model.pedals import set_pedal_params
    from dawvas.ui.pedals.twin import TwinDriveWidget

    project, track = Project(), Track("violão")
    rack = PedalRack(tmp_path)
    commands = []
    rack.edit.connect(commands.append)
    rack.resize(900, 300)
    rack.show()
    rack.show_track(track)
    rack._add("twin_drive")
    commands.pop().redo(project)
    rack.sync()
    (pedal,) = rack.pedals
    assert isinstance(pedal, TwinDriveWidget) and not pedal.footswitch.isVisible()
    slot = track.fx[0]
    assert (slot.params["a_on"], slot.params["b_on"]) == (1.0, 0.0)  # starts as MÉDICO

    medico, monstro = pedal.switches
    QTest.mouseClick(monstro, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    command = commands.pop()
    command.redo(project)
    assert (slot.params["a_on"], slot.params["b_on"]) == (1.0, 1.0) and not slot.bypass
    QTest.mouseClick(medico, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    commands.pop().redo(project)
    assert slot.params["a_on"] == 0.0
    command.undo(project)  # one undo step per footswitch
    assert slot.params["b_on"] == 0.0
    assert set_pedal_params(slot, {"a_on": 0.0}) is None  # unchanged: no command
    assert not rack.grab().isNull()


def test_long_knob_names_widen_the_pedal(qapp) -> None:
    from dawvas.fx.chain import default_params
    from dawvas.fx.compressor import Compressor
    from dawvas.model.project import FxSlot
    from dawvas.ui.pedals.pedal import SIZE, PedalWidget

    widget = PedalWidget(FxSlot("compressor", default_params("compressor")), Compressor, 1)
    assert widget.width() > SIZE.width()  # COMPRESSÃO fits at the normal size
