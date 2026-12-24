"""Preset comparison: calculation, table window, and applying a preset."""

import ast
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import auto_tune, preset_compare
from pcie_eq.gui.channel_menu import build_reflection_channel
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.preset_compare import PresetResult, best_preset, compare_nrz_presets
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE

VIEWS = {"Channel": "Channel (Before RX EQ)", "CTLE": "CTLE", "DFE": "DFE (Sample Margin)"}


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture
def win(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    qapp.processEvents()
    yield window
    window.close()


def _result(preset, eye):
    return PresetResult(preset=preset, tx=(0.0, 0.0), eye=eye, errors=0, measured=492, phase=16)


def test_best_is_the_first_largest_open_eye():
    assert best_preset([_result(0, 0.1), _result(1, 0.5), _result(2, 0.5)]).preset == 1
    assert best_preset([_result(0, -0.1), _result(1, 0.0)]) is None


def test_core_has_no_gui_imports():
    for module in (auto_tune, preset_compare):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        names = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        assert not any("gui" in name or "PyQt" in name for name in names)


def test_unknown_stage_is_refused():
    with pytest.raises(ValueError, match="Unknown stage"):
        compare_nrz_presets(NrzSimulationConfig(), "FFE")


def test_wrong_decisions_do_not_look_like_an_open_eye():
    """Grouping by sample sign would rank Preset 9 (eye 0.23) first here although many of its bits are wrong."""
    symbols = 2 * generate_random_nrz_bits(512, seed=1) - 1
    config = NrzSimulationConfig(symbols=symbols, channel=build_reflection_channel(0.01, -0.5, 96))
    results = {result.preset: result for result in compare_nrz_presets(config, "Channel")}
    assert results[9].errors > 50 and results[9].eye < 0
    assert best_preset(list(results.values())).preset == 10
    assert results[10].errors == 0 and results[10].eye > 0
    # After the end of the bit, the last one of 512 has no sample. 20 are the warm-up.
    assert {result.measured for result in results.values() if result.phase >= 32} == {491}
    assert {result.measured for result in results.values() if result.phase < 32} <= {492}


@pytest.mark.parametrize("stage", list(VIEWS))
@pytest.mark.parametrize("noise", [0, 40])
def test_applied_nrz_preset_shows_the_table_values(win, stage, noise):
    win.rx_view_combo.setCurrentText(VIEWS[stage])
    win.slider_ctle["slider"].setValue(200)
    win.slider_noise["slider"].setValue(noise)
    win.slider_jitter["slider"].setValue(noise // 2)
    table = win.nrz_preset_table
    table.show_table()
    results = list(table.results)
    assert [result.preset for result in results] == list(PCIE_PRESET_DB_TABLE)
    for row, result in enumerate(results):
        table.table.cellClicked.emit(row, 0)
        assert win.current_preset == win.preset_combo.currentText() == f"Preset {result.preset}"
        assert result.errors == 0
        assert win.eye_metrics["eye_height"] == pytest.approx(result.eye, abs=1e-12)
        assert win.sampling_phase_current == result.phase
        if stage == "DFE":
            assert (win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current) == result.dfe_taps
        else:
            assert result.dfe_taps is None
    # The receiver settings of the previously applied preset must not influence the comparison.
    table.update_now()
    assert table.results == results


def test_applied_values_equal_the_auto_buttons(win):
    win.rx_view_combo.setCurrentText(VIEWS["DFE"])
    win.preset_combo.setCurrentText("Preset 7")
    win.on_auto_phase()
    win.on_auto_dfe()
    result = compare_nrz_presets(win.nrz_config(200), "DFE")[7]
    assert win.sampling_phase_current == result.phase
    assert (win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current) == result.dfe_taps


def test_applied_pam4_preset_shows_the_table_values(win):
    win.pam4_slider_noise["slider"].setValue(60)
    win.tabs.setCurrentIndex(1)
    win.action_compare_presets.trigger()
    table = win.pam4_preset_table
    assert table.isVisible() and not win.nrz_preset_table.isVisible()
    results = list(table.results)
    assert [result.preset for result in results] == list(PCIE_GEN6_PRESET_TAP_TABLE)
    assert any(result.errors for result in results)
    for row, result in enumerate(results):
        table.table.cellClicked.emit(row, 0)
        assert win.gen6_preset_current == win.gen6_preset_combo.currentText() == result.preset
        assert win.pam4_eye_metrics["minimum_eye"] == result.eye
        assert (win.pam4_symbol_errors, win.pam4_measured_symbols) == (result.errors, result.measured)
        assert win.pam4_t_center_phase == result.phase


def test_table_text_marks_the_best_and_selects_the_current_preset(win):
    win.on_reset_all()
    table = win.nrz_preset_table
    win.action_compare_presets.trigger()
    best = best_preset(table.results)
    names = [table.table.item(row, 0).text() for row in range(table.table.rowCount())]
    assert [name for name in names if name.endswith("(best)")] == [f"Preset {best.preset} (best)"]
    assert table.table.currentRow() == 4 and table.table.selectionModel().selectedRows()
    assert table.table.item(10, 1).text() == "0.00 / -7.96"
    win.on_auto_phase()
    assert table.table.item(4, 2).text() == f"{win.eye_metrics['eye_height']:.4f}"
    assert table.table.columnCount() == 5

    win.slider_cm1["slider"].setValue(-50)
    win.rx_view_combo.setCurrentText(VIEWS["DFE"])
    table.update_now()
    assert table.table.columnCount() == 6
    assert table.summary.text().startswith("Measured after: DFE")
    assert not table.table.selectionModel().selectedRows()


def test_closed_eyes_have_no_best(win):
    table = win.pam4_preset_table
    table._compare = lambda: ("Channel", [_result("Q0", -0.2), _result("Q1", 0.0)])
    table.show_table()
    assert table.summary.text() == "Measured after: Channel    Every eye is closed."
    assert not any("best" in table.table.item(row, 0).text() for row in range(2))


def test_open_window_follows_the_settings_and_a_closed_one_costs_nothing(qapp, win):
    calls = []
    table = win.nrz_preset_table
    compare = table._compare
    table._compare = lambda: calls.append(1) or compare()
    win.slider_noise["slider"].setValue(20)
    assert not table._timer.isActive() and not calls

    table.show_table()
    before = [result.eye for result in table.results]
    for value in (40, 60, 80):
        win.slider_noise["slider"].setValue(value)
    assert len(calls) == 1 and table._timer.isActive()
    table._timer.timeout.emit()
    assert len(calls) == 2
    assert not np.allclose(before, [result.eye for result in table.results])


def test_main_window_closes_the_table(qapp):
    window = PCIeTxEqSimulator()
    window.show()
    window.nrz_preset_table.show_table()
    window.close()
    qapp.processEvents()
    assert not window.nrz_preset_table.isVisible()


def test_patterns_with_one_kind_of_bit_do_not_fail():
    config = NrzSimulationConfig(symbols=np.ones(512))
    for stage in VIEWS:
        results = compare_nrz_presets(replace(config, noise_rms=0.01), stage)
        assert len(results) == 11 and all(np.isfinite(result.eye) for result in results)
