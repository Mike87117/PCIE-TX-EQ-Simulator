"""Channels made of several parts, against chain matrices, and the window that edits them."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QFileDialog, QMessageBox

from main import PCIeTxEqSimulator
from pcie_eq.cascade import (
    EXAMPLES, MAX_PARTS, Cascade, Part, calculate_cascade, cascade_channel, part_ends, part_loss, use_file,
)
from pcie_eq.gui.channel_menu import CASCADE, LOWPASS, TOUCHSTONE
from pcie_eq.lossy_line import build_lossy_line
from pcie_eq.tdr import calculate_tdr
from pcie_eq.touchstone import PORT_PAIRS, check_s21, load_touchstone
from test_tdr import FREQUENCY, PS, THREE_PARTS, cascade as chain_of_lines, four_port_text, two_port_text

MIXED = Cascade((
    Part("Package", 3.0, 70.0, 150.0, 110.0, 90.0), Part("Board", 8.0, 95.0, 900.0),
    Part("Connector", 1.0, 110.0, 40.0, 0.0, 60.0), Part("Card", 5.0, 85.0, 400.0, 20.0, 110.0),
), 16.0, 100.0)


def chain_matrix(cascade, frequency):
    """S11, S21 and S22 from the product of the chain matrices of all lines and capacitances."""
    total = np.tile(np.eye(2, dtype=complex), (frequency.size, 1, 1))
    x = frequency / (cascade.loss_frequency_ghz * 1e9)
    one, zero = np.ones(frequency.size), np.zeros(frequency.size)
    for part in cascade.parts:
        half = part.loss_db * np.log(10) / 40
        gamma = 2j * np.pi * frequency * part.delay_ps * PS
        gamma = gamma + half * ((1 + 1j) * np.sqrt(x) + x * (1 - 2j / np.pi * np.log(x)))
        ohm = part.impedance_ohm
        # Two equal capacitances to ground act as half of one between the lines.
        for matrix in (
            [[one, zero], [1j * np.pi * frequency * part.c_in_ff * 1e-15, one]],
            [[np.cosh(gamma), ohm * np.sinh(gamma)], [np.sinh(gamma) / ohm, np.cosh(gamma)]],
            [[one, zero], [1j * np.pi * frequency * part.c_out_ff * 1e-15, one]],
        ):
            total = total @ np.moveaxis(np.array(matrix), 2, 0)
    ohm = cascade.termination_ohm
    a, b, c, d = total[:, 0, 0], total[:, 0, 1] / ohm, total[:, 1, 0] * ohm, total[:, 1, 1]
    return (a + b - c - d) / (a + b + c + d), 2 / (a + b + c + d), (-a + b - c + d) / (a + b + c + d)


def _lossless(ends, reference=100.0):
    return Cascade(tuple(Part(f"P{i}", 0.0, ohm, delay / PS) for i, (ohm, delay) in enumerate(ends)), 16.0, reference)


def _file_part(tmp_path, name, parts, frequency=FREQUENCY):
    path = tmp_path / name
    path.write_text(two_port_text(parts, frequency), encoding="utf-8")
    return use_file(Part(name), name, load_touchstone(path))


# ---------- Calculation ----------

@pytest.mark.parametrize("cascade", [MIXED, *EXAMPLES.values()], ids=["mixed", *EXAMPLES])
def test_parts_equal_the_product_of_chain_matrices(cascade):
    data = calculate_cascade(cascade)
    s11, s21, s22 = chain_matrix(cascade, data.frequency_hz[1:])
    np.testing.assert_allclose(data.s21[1:], s21, atol=1e-9)
    np.testing.assert_allclose(data.reflection[0][1:], s11, atol=1e-9)
    np.testing.assert_allclose(data.reflection[1][1:], s22, atol=1e-9)
    assert data.s21[0] == pytest.approx(1.0)
    assert data.reference_ohm == cascade.termination_ohm


def test_one_matched_part_is_the_lossy_line():
    channel = cascade_channel(Cascade((Part("Line", 15.0, 85.0, 500.0),), 8.0), 16e9).impulse_source
    line = build_lossy_line(15.0).impulse_source
    first, second = (
        np.array(source.values)[source.impulse_zero_index:source.impulse_zero_index + 400] for source in (channel, line)
    )
    np.testing.assert_allclose(first, second, atol=0.01 * max(second))


def test_a_part_can_be_split():
    whole = calculate_cascade(Cascade((Part("Line", 12.0, 92.0, 800.0),), 16.0))
    halves = calculate_cascade(Cascade((Part("A", 4.0, 92.0, 300.0), Part("B", 8.0, 92.0, 500.0)), 16.0))
    np.testing.assert_allclose(halves.s21, whole.s21, atol=1e-12)
    np.testing.assert_allclose(halves.reflection, whole.reflection, atol=1e-12)


def test_no_energy_appears_without_loss():
    data = calculate_cascade(_lossless(THREE_PARTS))
    np.testing.assert_allclose(np.abs(data.s21) ** 2 + np.abs(data.reflection[0]) ** 2, 1.0, atol=1e-12)


@pytest.mark.parametrize("frequency, limit", [
    (FREQUENCY, 1e-7), (np.arange(1, 1001) * 50e6, 1e-5), (300e3 + np.arange(5000) * 10e6, 1e-7),
    (np.geomspace(1e6, 50e9, 2001), 5e-3),
], ids=["regular", "coarse", "offset", "logarithmic"])
def test_files_behind_each_other_equal_the_whole_line(tmp_path, frequency, limit):
    parts = tuple(_file_part(tmp_path, f"part{i}.s2p", [part], frequency) for i, part in enumerate(THREE_PARTS))
    cascade = Cascade(parts, 16.0, 100.0)
    data = calculate_cascade(cascade)
    assert data.frequency_hz[-1] <= frequency[-1] * (1 + 1e-9)
    s11, s21, s22 = chain_of_lines(np.maximum(data.frequency_hz, 1e-3), THREE_PARTS)
    np.testing.assert_allclose(data.s21, s21, atol=limit)
    np.testing.assert_allclose(data.reflection, (s11, s22), atol=limit)
    assert part_ends(cascade) == pytest.approx([0.3, 0.5, 1.0], abs=1e-3)


def test_a_file_and_a_line_can_be_mixed(tmp_path):
    parts = (_file_part(tmp_path, "a.s2p", THREE_PARTS[:2]), Part("Line", 0.0, 110.0, 500.0))
    data = calculate_cascade(Cascade(parts, 16.0, 85.0))
    s11, s21, s22 = chain_of_lines(np.maximum(data.frequency_hz, 1e-3), THREE_PARTS, 85.0)
    np.testing.assert_allclose(data.s21, s21, atol=1e-7)
    np.testing.assert_allclose(data.reflection, (s11, s22), atol=1e-7)


@pytest.mark.parametrize("pairs, lines", zip(PORT_PAIRS, (((1, 2), (3, 4)), ((1, 3), (2, 4)), ((1, 4), (2, 3)))))
def test_a_four_port_file_is_used_as_a_pair(tmp_path, pairs, lines):
    path = tmp_path / "pair.s4p"
    path.write_text(four_port_text(THREE_PARTS, lines), encoding="utf-8")
    part = use_file(Part("Pair", c_in_ff=30.0), "pair.s4p", load_touchstone(path))
    assert (part.data.port_pairs, part.data.reference_ohm, part.c_in_ff) == (None, 100.0, 30.0)
    s11, s21, s22 = chain_of_lines(FREQUENCY, THREE_PARTS)
    np.testing.assert_allclose(np.abs(part.data.s21), np.abs(s21), atol=1e-7)
    np.testing.assert_allclose(part.data.reflection, (s11, s22), atol=1e-7)


@pytest.mark.parametrize("reference, expected", [(50.0, 100.0), (42.5, 85.0), (85.0, 85.0), (100.0, 100.0)])
def test_a_two_port_file_of_one_line_stands_for_the_pair(reference, expected):
    one = np.ones(FREQUENCY.size)
    data = check_s21(FREQUENCY, 0.9 * one, reflections=((0.1 * one, 0.1 * one),), reference_ohm=reference)
    assert use_file(Part("A"), "a.s2p", data).data.reference_ohm == expected


def test_impedances_are_found_again():
    low, high = calculate_tdr(calculate_cascade(_lossless(THREE_PARTS))).extremes()
    assert (low[0], high[0]) == pytest.approx((70.0, 110.0), abs=0.5)


def test_budgets_add_up():
    totals = [sum(part_loss(c, part, c.loss_frequency_ghz * 1e9) for part in c.parts) for c in EXAMPLES.values()]
    assert totals == pytest.approx([22.0, 28.0, 36.0])


@pytest.mark.parametrize("rate", [2.5e9, 5e9, 8e9, 16e9, 32e9, 64e9])
@pytest.mark.parametrize("name", EXAMPLES)
def test_every_example_works_at_every_rate(name, rate):
    source = cascade_channel(EXAMPLES[name], rate).impulse_source
    assert 0.85 < sum(source.values) <= 1.001


@pytest.mark.parametrize("cascade, message", [
    (Cascade((), 16.0), "needs 1 to 8 parts"),
    (Cascade((Part("A"),) * (MAX_PARTS + 1), 16.0), "needs 1 to 8 parts"),
    (Cascade((Part("A", delay_ps=9000.0),) * 3, 16.0), "add up to 27000 ps. At most 20000 ps"),
])
def test_impossible_parts_are_explained(cascade, message):
    with pytest.raises(ValueError, match=message):
        calculate_cascade(cascade)


def test_too_many_points_are_refused():
    frequency = np.arange(1, 12_001) * 1e6
    one = np.ones(frequency.size)
    data = check_s21(frequency, one, reflections=((0 * one, 0 * one),), reference_ohm=100.0)
    part = use_file(Part("A"), "a.s2p", data)
    calculate_cascade(Cascade((part,), 16.0))
    with pytest.raises(ValueError, match="more than 20001 frequency points"):
        calculate_cascade(Cascade((part, part), 16.0))


@pytest.mark.parametrize("frequency, parts, message", [
    (np.arange(1, 251) * 200e6, [(85.0, 2200 * PS)], "a.s2p: the frequency step of 200 MHz is too large"),
    (np.arange(6, 1001) * 50e6, [(85.0, 2000 * PS)], "a.s2p starts at 300 MHz. .*needs 37.5 MHz"),
])
def test_unsuitable_files_are_explained(tmp_path, frequency, parts, message):
    with pytest.raises(ValueError, match=message):
        _file_part(tmp_path, "a.s2p", parts, frequency)


def test_a_file_without_reflections_is_refused():
    with pytest.raises(ValueError, match="no reflections"):
        use_file(Part("A"), "a.s2p", check_s21(FREQUENCY, np.ones(FREQUENCY.size)))


# ---------- Window ----------

@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()


@pytest.fixture
def parts(win):
    win.channel_menu.combo.setCurrentText(CASCADE)
    win.channel_menu.parts_button.click()
    return win.nrz_parts


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[-1]))
    return shown


def _names(window):
    return [window.table.item(row, 0).text() for row in range(window.table.rowCount())]


def test_the_model_is_used(win, parts):
    menu = win.channel_menu
    assert parts.isVisible() and not menu.parts_row.isHidden() and not win.slider_alpha["slider"].isEnabled()
    assert menu.parts_label.text() == "4 parts, 28.2 dB at 8 GHz"
    assert menu.describe(0.08) == "Parts, 28.2 dB"
    assert "Root Package (5 dB, 87.5 Ω, 180 ps, 110 fF at its input, 110 fF at its output)" in menu.full_description(0.08)
    assert menu.channel_config(0.08) is cascade_channel(EXAMPLES["PCIe 4.0 Budget, 28 dB"], 16e9, 32)
    assert _names(parts) == ["Root Package", "System Board", "CEM Connector", "Add-in Card"]
    assert parts.summary.text() == (
        "Whole channel at Nyquist (8 GHz): 28.2 dB = 28.0 dB of the parts + 0.2 dB from reflections and capacitances\n"
        "Largest loss: System Board, 13.5 dB (48% of the parts)"
    )


def test_a_higher_rate_has_more_loss(win, parts):
    win.channel_menu.rate_combo.setCurrentText("32 GT/s")
    assert parts.table.horizontalHeaderItem(6).text() == "At 16 GHz (dB)"
    # Half of the loss grows with the square root of the frequency, and half with the frequency.
    assert parts.table.item(1, 6).text() == f"{13.5 * (0.5 * 2 ** 0.5 + 0.5 * 2):.1f}"


def test_cells_change_the_channel(win, parts):
    before = win.eye_metrics["eye_height"]
    parts.table.item(1, 1).setText("3")
    assert win.channel_menu.cascade.parts[1].loss_db == 3.0
    assert win.eye_metrics["eye_height"] > before
    parts.table.item(1, 0).setText(" Main <b>Board ")
    assert win.channel_menu.cascade.parts[1].name == "Main _b>Board"
    parts.table.item(1, 0).setText("")
    assert _names(parts)[1] == "Main _b>Board"


@pytest.mark.parametrize("text", ["300", "19.9", "nan", "", "abc"])
def test_a_wrong_number_is_explained_and_not_used(win, parts, text):
    before = win.channel_menu.cascade
    parts.table.item(0, 2).setText(text)
    assert win.channel_menu.cascade is before and parts.table.item(0, 2).text() == "87.5"
    assert "Impedance (Ω) must be a number from 20 to 200." in parts.message.text()
    parts.table.item(0, 2).setText("90")
    assert parts.message.isHidden()


def test_parts_that_do_not_work_are_not_used(win, parts):
    before = win.channel_menu.cascade
    for row in (0, 1):
        parts.table.item(row, 3).setText("9000")
    assert win.channel_menu.cascade.parts[1].delay_ps == 9000.0
    parts.table.item(2, 3).setText("9999")
    assert "add up to 28699 ps" in parts.message.text()
    assert win.channel_menu.cascade.parts[2] == before.parts[2] and parts.table.item(2, 3).text() == "60"


def test_buttons_change_the_order(win, parts):
    parts.table.selectRow(1)
    parts.down_button.click()
    assert _names(parts) == ["Root Package", "CEM Connector", "System Board", "Add-in Card"]
    assert parts.table.currentRow() == 2
    parts.up_button.click()
    parts.up_button.click()
    assert _names(parts)[0] == "System Board" and not parts.up_button.isEnabled()
    parts.add_button.click()
    assert _names(parts)[:2] == ["System Board", "New Part"] and parts.table.currentRow() == 1
    while parts.add_button.isEnabled():
        parts.add_button.click()
    assert parts.table.rowCount() == MAX_PARTS
    while parts.delete_button.isEnabled():
        parts.delete_button.click()
    assert parts.table.rowCount() == 1 and win.channel_menu.parts_label.text().startswith("1 part,")


def test_common_values_and_examples(win, parts):
    for edit, text in ((parts.frequency_edit, "16"), (parts.termination_edit, "100")):
        edit.setText(text)
        edit.editingFinished.emit()
    cascade = win.channel_menu.cascade
    assert (cascade.loss_frequency_ghz, cascade.termination_ohm) == (16.0, 100.0)
    parts.example_combo.setCurrentIndex(3)
    parts.example_combo.activated.emit(3)
    assert win.channel_menu.cascade == EXAMPLES["PCIe 5.0 Budget, 36 dB"]
    assert parts.example_combo.currentText() == "PCIe 5.0 Budget, 36 dB"
    win.action_undo.trigger()
    assert parts.example_combo.currentText() == "Load Example"
    assert win.channel_menu.cascade is cascade and parts.termination_edit.text() == "100"


def test_the_name_of_the_example_is_shown_until_a_part_changes(win, parts):
    def choose(index):
        parts.example_combo.setCurrentIndex(index)
        parts.example_combo.activated.emit(index)

    combo, name = parts.example_combo, "PCIe 3.0 Budget, 22 dB"
    choose(1)
    assert combo.currentText() == name
    choose(0)  # Not an example, so nothing changes.
    assert combo.currentText() == name and win.channel_menu.cascade == EXAMPLES[name]
    parts.table.item(1, 1).setText("3")
    assert combo.currentText() == "Load Example"
    win.action_undo.trigger()
    assert combo.currentText() == name
    parts.table.item(1, 1).setText("3")
    choose(1)
    assert combo.currentText() == name and win.channel_menu.cascade == EXAMPLES[name]


def test_every_change_is_one_undo_step(win, parts):
    parts.table.item(1, 1).setText("3")
    parts.table.item(1, 1).setText("4")
    win.action_undo.trigger()
    assert parts.table.item(1, 1).text() == "3"
    win.action_undo.trigger()
    assert parts.table.item(1, 1).text() == "13.5" and win.channel_menu.model == CASCADE


def test_a_file_can_be_a_part(win, parts, tmp_path, monkeypatch):
    path = tmp_path / "board.s2p"
    path.write_text(two_port_text(THREE_PARTS), encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    parts.table.selectRow(1)
    parts.file_button.click()
    part = win.channel_menu.cascade.parts[1]
    assert (part.name, part.file_name) == ("System Board", "board.s2p")
    assert [parts.table.item(1, column).text() for column in range(1, 6)] == ["file"] * 3 + ["0", "0"]
    assert "System Board (board.s2p)" in win.channel_menu.full_description(0.08)
    parts.table.item(1, 4).setText("50")
    assert win.channel_menu.cascade.parts[1] == replace(part, c_in_ff=50.0)
    parts.line_button.click()
    assert win.channel_menu.cascade.parts[1].data is None and not parts.line_button.isEnabled()


def test_a_wrong_file_is_explained(win, parts, tmp_path):
    before = win.channel_menu.cascade
    path = tmp_path / "wrong.s2p"
    path.write_text("nothing", encoding="utf-8")
    parts.load_file(str(path))
    assert "wrong.s2p cannot be used.\n" in parts.message.text()
    parts.load_file(str(tmp_path / "missing.s2p"))
    assert "missing.s2p cannot be used.\n" in parts.message.text()
    assert win.channel_menu.cascade is before


def test_a_rate_beyond_a_file_is_refused(win, parts, tmp_path, warnings):
    path = tmp_path / "board.s2p"
    path.write_text(two_port_text(THREE_PARTS, np.arange(1, 1501) * 10e6), encoding="utf-8")
    parts.table.selectRow(1)
    parts.load_file(str(path))
    menu = win.channel_menu
    assert menu.parts_label.text().endswith("limited data")
    menu.rate_combo.setCurrentText("32 GT/s")
    assert menu.rate == "16 GT/s" and "cannot be used at 32 GT/s" in warnings.pop()
    # Another model can use the rate, but then the parts cannot be chosen.
    menu.combo.setCurrentText(LOWPASS)
    menu.rate_combo.setCurrentText("32 GT/s")
    assert menu.rate == "32 GT/s" and not warnings and "not Cascaded Parts now" in parts.message.text()
    menu.combo.setCurrentText(CASCADE)
    assert menu.model == LOWPASS and "cannot be used at 32 GT/s" in warnings.pop()


def test_the_tabs_have_their_own_parts(win, parts):
    win.pam4_channel_menu.combo.setCurrentText(CASCADE)
    win.pam4_channel_menu.parts_button.click()
    assert win.pam4_parts.table.item(1, 1).text() == "16"
    win.pam4_parts.table.item(1, 1).setText("2")
    assert parts.table.item(1, 1).text() == "13.5"
    assert win.pam4_channel_menu.describe(0.08).startswith("Parts, 22.")


def test_impedance_window_names_the_parts(win, parts):
    win.action_tdr.trigger()
    window = win.nrz_tdr
    assert "Cascaded Parts: SDD11 and SDD22, reference 85 Ω" in window.summary.text()
    assert [mark.label.format for mark in window.part_marks] == _names(parts)
    positions = [mark.value() for mark in window.part_marks]
    assert positions == pytest.approx(np.array([0, 180, 2180, 2240]) / 2940 * window.result.delay_s / PS)
    parts.table.item(1, 2).setText("60")
    assert "Lowest impedance: 6" in window.summary.text()
    parts.delete_button.click()
    assert len(window.part_marks) == 3
    win.channel_menu.combo.setCurrentText(TOUCHSTONE)
    assert window.part_marks == [] and window.result is None


# ---------- Settings file ----------

def test_parts_are_saved(win, parts, tmp_path):
    path = tmp_path / "board.s2p"
    path.write_text(two_port_text(THREE_PARTS), encoding="utf-8")
    parts.table.selectRow(1)
    parts.load_file(str(path))
    parts.table.item(0, 1).setText("4.5")
    before, height = win.channel_menu.cascade, win.eye_metrics["eye_height"]
    settings = str(tmp_path / "settings.json")
    win.save_settings(settings)
    win.channel_menu.set_cascade(EXAMPLES["PCIe 3.0 Budget, 22 dB"])
    win.load_settings(settings)
    after = win.channel_menu.cascade
    assert win.channel_menu.model == CASCADE and win.eye_metrics["eye_height"] == height
    assert [replace(part, data=None) for part in after.parts] == [replace(part, data=None) for part in before.parts]
    np.testing.assert_array_equal(after.parts[1].data.reflection, before.parts[1].data.reflection)
    assert _names(parts)[1] == "System Board"


def test_a_version_15_file_gets_the_usual_parts(win):
    win.load_settings(str(Path(__file__).parent / "data" / "settings_v15.json"))
    menu = win.channel_menu
    assert menu.model == TOUCHSTONE and menu.cascade == EXAMPLES["PCIe 4.0 Budget, 28 dB"]
    assert win.pam4_channel_menu.cascade == EXAMPLES["PCIe 5.0 Budget, 36 dB"]
    assert win.eye_metrics["eye_height"] == pytest.approx(1.1997498735222558, abs=1e-9)
    assert menu.s_parameters[0].reflection is not None


def _part(**change):
    return lambda cascade: cascade["parts"][0].update(change)


@pytest.mark.parametrize("change, message", [
    (lambda cascade: cascade.update(parts=[]), "parts must be a list of 1 to 8 parts"),
    (lambda cascade: cascade.update(parts=cascade["parts"] * 3), "parts must be a list of 1 to 8 parts"),
    (lambda cascade: cascade.update(termination_ohm=0), "termination_ohm must be a number from 20 to 200"),
    (_part(loss_db=-1), r"parts\[0\].loss_db must be a number from 0 to 40"),
    (_part(name=5), r"parts\[0\].name must be a text"),
    (_part(extra=1), "extra is not a known setting"),
    (_part(s_parameters={}), r"parts\[0\].s_parameters.file_name must be a text"),
    (lambda cascade: [part.update(delay_ps=9000) for part in cascade["parts"]], "add up to 36000 ps"),
])
def test_damaged_parts_are_refused(win, tmp_path, change, message):
    path = tmp_path / "settings.json"
    win.save_settings(str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data["nrz"]["channel"]["cascade"])
    path.write_text(json.dumps(data), encoding="utf-8")
    before = win.channel_menu.cascade
    with pytest.raises(ValueError, match=message):
        win.load_settings(str(path))
    assert win.channel_menu.cascade is before
