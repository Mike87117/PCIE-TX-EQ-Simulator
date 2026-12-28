"""Behaviour of the NRZ Test Pattern menu."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui.constants import BIT_COUNT
from pcie_eq.nrz_patterns import MENU_PATTERNS, NRZ_PATTERNS, RANDOM_PATTERN, generate_nrz_pattern_bits
from pcie_eq.gui.settings_file import apply_settings, check_settings, collect_settings
from pcie_eq.patterns import generate_prbs_bits


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    yield window
    window.close()


def _drawn(win):
    return [np.nan_to_num(axis).tolist() for curve in (win.tx_curve, win.ch_curve, win.eye_curve) for axis in curve.getOriginalDataset()]


def test_menu_lists_random_first_and_by_default(win):
    items = [win.pattern_combo.itemText(i) for i in range(win.pattern_combo.count())]
    assert items == [
        "Random", "PRBS7", "Alternating (0101)", "Long Run (8 bits)", "Single Bit Pulse", "Single Transition",
    ]
    assert win.pattern_combo.currentText() == RANDOM_PATTERN
    assert win.btn_new_wave.isEnabled()


@pytest.mark.parametrize("order", [7, 9, 15, 23, 31])
def test_prbs_entries_match_the_core_generator(order):
    assert np.array_equal(generate_nrz_pattern_bits(f"PRBS{order}"), generate_prbs_bits(order, BIT_COUNT))


def test_deterministic_entries_have_the_described_shape():
    edges = {name: np.flatnonzero(np.diff(generate_nrz_pattern_bits(name))) for name in NRZ_PATTERNS}
    assert len(edges["Alternating (0101)"]) == BIT_COUNT - 1
    assert set(np.diff(edges["Long Run (8 bits)"])) == {8}
    assert edges["Single Bit Pulse"].tolist() == [43, 44]
    assert edges["Single Transition"].tolist() == [43]


@pytest.mark.parametrize("name", MENU_PATTERNS[1:])
def test_selecting_a_pattern_redraws_every_view(win, name):
    dtype = win.bits.dtype
    before = _drawn(win)
    win.pattern_combo.setCurrentText(name)
    assert np.array_equal(win.bits, generate_nrz_pattern_bits(name))
    assert np.array_equal(win.symbols, 2 * win.bits - 1)
    assert win.bits.dtype == win.symbols.dtype == dtype
    assert _drawn(win) != before
    assert not win.btn_new_wave.isEnabled()
    for view in range(win.rx_view_combo.count()):
        win.rx_view_combo.setCurrentIndex(view)
        assert all(np.isfinite(value) for value in win.eye_metrics.values())


def test_single_bit_pulse_is_visible_in_the_dfe_view(win):
    win.pattern_combo.setCurrentText("Single Bit Pulse")
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    assert np.count_nonzero(win.dfe_plot.after.getOriginalDataset()[1] > 0) == 1


def test_returning_to_random_restores_the_same_waveform(win):
    win.btn_new_wave.click()
    bits, drawn = win.bits.copy(), _drawn(win)
    win.pattern_combo.setCurrentText("PRBS7")
    win.pattern_combo.setCurrentText(RANDOM_PATTERN)
    assert np.array_equal(win.bits, bits)
    assert _drawn(win) == drawn
    assert win.btn_new_wave.isEnabled()


def test_patterns_do_not_change_the_random_sequence(qapp):
    plain, switched = PCIeTxEqSimulator(), PCIeTxEqSimulator()
    try:
        for name in MENU_PATTERNS:
            switched.pattern_combo.setCurrentText(name)
        switched.pattern_combo.setCurrentText(RANDOM_PATTERN)
        plain.btn_new_wave.click()
        switched.btn_new_wave.click()
        assert np.array_equal(plain.bits, switched.bits)
    finally:
        plain.close()
        switched.close()


def test_reset_all_returns_to_random_and_other_resets_keep_the_pattern(win):
    bits = win.bits.copy()
    win.pattern_combo.setCurrentText("PRBS7")
    for action in (win.action_reset_no_eq, win.action_reset_channel, win.action_reset_rx):
        action.trigger()
        assert win.pattern_combo.currentText() == "PRBS7"
    win.preset_combo.setCurrentText("Preset 7")
    assert np.array_equal(win.bits, generate_nrz_pattern_bits("PRBS7"))
    win.action_reset_all.trigger()
    assert win.pattern_combo.currentText() == RANDOM_PATTERN
    assert np.array_equal(win.bits, bits)


@pytest.mark.parametrize("order", [9, 15, 23, 31])
def test_a_settings_file_can_still_use_a_longer_prbs(win, order):
    """It is in the menu only as long as it is used, and undo can return to it."""
    name = f"PRBS{order}"

    def items():
        return [win.pattern_combo.itemText(i) for i in range(win.pattern_combo.count())]

    settings = collect_settings(win)
    settings["nrz"]["pattern"] = name
    apply_settings(win, check_settings(settings))
    assert win.pattern_combo.currentText() == name and items() == [*MENU_PATTERNS, name]
    assert np.array_equal(win.bits, generate_prbs_bits(order, BIT_COUNT))
    assert collect_settings(win)["nrz"]["pattern"] == name

    win.show()
    win.undo_history.begin_step()  # Two quick changes of one setting would be one step.
    win.pattern_combo.setCurrentText("PRBS7")
    QApplication.processEvents()
    assert items() == list(MENU_PATTERNS) and np.array_equal(win.bits, generate_prbs_bits(7, BIT_COUNT))
    win.action_undo.trigger()
    assert win.pattern_combo.currentText() == name and np.array_equal(win.bits, generate_prbs_bits(order, BIT_COUNT))
    win.action_reset_all.trigger()
    assert win.pattern_combo.currentText() == RANDOM_PATTERN and items() == list(MENU_PATTERNS)


def test_one_longer_prbs_replaces_another(win):
    for name in ("PRBS15", "PRBS31"):
        win.select_nrz_pattern(name)
    assert win.pattern_combo.count() == len(MENU_PATTERNS) + 1 and win.pattern_combo.currentText() == "PRBS31"
