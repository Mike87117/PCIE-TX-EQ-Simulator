"""Preset comparison: calculation, table window, and applying a preset."""

import ast
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import auto_tune, preset_compare
from pcie_eq.gui import preset_table
from pcie_eq.gui.channel_menu import build_reflection_channel
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.preset_compare import (
    PresetResult, SmallestOpening, best_opening, best_preset, compare_nrz_presets, compare_pam4_presets,
    preset_statistical_eye, smallest_opening,
)
from pcie_eq.statistical_eye import calculate_statistical_eye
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
    for table in (window.nrz_preset_table, window.pam4_preset_table):
        _wait(table)


def _wait(window):
    end = time.monotonic() + 60
    while window.is_busy():
        assert time.monotonic() < end, "The calculation did not finish."
        QApplication.processEvents()
        time.sleep(0.002)


def _texts(table, column):
    return [table.table.item(row, column).text() for row in range(table.table.rowCount())]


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
    win.on_auto_dfe()  # Switches the DFE on, so that the phase is chosen for it.
    win.on_auto_phase()
    result = compare_nrz_presets(win.nrz_config(), "DFE")[7]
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
    assert not any("best" in name for name in _texts(table, 0))
    _wait(table)
    openings = [smallest_opening(preset_statistical_eye(result), 1e-12) for result in table.results]
    best = best_opening(openings)
    assert [name for name in _texts(table, 0) if name.endswith("(best)")] == [f"Preset {best} (best)"]
    assert _texts(table, 2) == [f"{opening.height:.4f}" for opening in openings]
    assert _texts(table, 3) == [f"{opening.width_ui:.3f}" for opening in openings]
    assert table.table.currentRow() == 4 and table.table.selectionModel().selectedRows()
    assert table.table.item(10, 1).text() == "0.00 / -7.96"
    win.on_auto_phase()
    assert table.table.item(4, 4).text() == f"{win.eye_metrics['eye_height']:.4f}"
    assert table.table.columnCount() == 7

    win.slider_cm1["slider"].setValue(-50)
    win.rx_view_combo.setCurrentText(VIEWS["DFE"])
    table.update_now()
    assert table.table.columnCount() == 8
    assert table.summary.text().startswith("Measured after: DFE")
    assert not table.table.selectionModel().selectedRows()


def test_closed_eyes_have_no_best(win):
    table = win.pam4_preset_table
    win.pam4_slider_noise["slider"].setValue(win.pam4_slider_noise["slider"].maximum())
    config = win.pam4_config()
    table._compare = lambda: ("Channel", [
        replace(_result("Q0", -0.2), config=config), replace(_result("Q1", 0.0), config=replace(config, cm1=-0.1)),
    ])
    table.show_table()
    _wait(table)
    lines = table.summary.text().splitlines()
    assert lines[1].startswith("No preset reaches 1e-6. Lowest error rate: Q")
    assert lines[2] == "In the 492 simulated symbols: every eye is closed"
    assert _texts(table, 2) == _texts(table, 3) == ["closed", "closed"]
    assert table.table.item(0, 2).toolTip().startswith("Error rate at the sampling phase: ")
    assert not any("best" in name for name in _texts(table, 0))


def test_best_opening_is_the_first_largest_height():
    def opening(height):
        return SmallestOpening(height=height, width_ui=0.1, error_rate=1e-14)

    assert best_opening([opening(0.1), opening(0.5), opening(0.5)]) == 1
    assert best_opening([opening(0.0), opening(0.0)]) is None


def test_smallest_opening_takes_the_worst_pam4_eye():
    config = Pam4SimulationConfig(symbols=np.tile([-1, 1 / 3, 1, -1 / 3], 128), noise_rms=0.02, jitter_rms=0.01)
    result = compare_pam4_presets(config, "DFE")[3]
    eye = preset_statistical_eye(result)
    openings = [eye.opening(index, 1e-6) for index in range(3)]
    found = smallest_opening(eye, 1e-6)
    assert found.height == min(opening.height for opening in openings) > 0
    assert found.width_ui == min(opening.width_ui for opening in openings) > 0
    assert found.error_rate == max(opening.error_rate for opening in openings)


@pytest.mark.parametrize("tab, row", [(0, 6), (0, 9), (1, 0), (1, 3)])
@pytest.mark.parametrize("stage", ["Channel", "DFE"])
def test_height_and_width_equal_the_statistical_eye_window(win, tab, row, stage):
    """After applying a preset, the statistical eye of the tab must show the values of the table."""
    (win.pam4_slider_noise if tab else win.slider_noise)["slider"].setValue(20)
    (win.pam4_rx_view_combo if tab else win.rx_view_combo).setCurrentText(VIEWS[stage])
    table = win.pam4_preset_table if tab else win.nrz_preset_table
    table.show_table()
    result = table.results[row]
    table.table.cellClicked.emit(row, 0)
    config = win.pam4_config() if tab else win.nrz_config()
    np.testing.assert_array_equal(
        preset_statistical_eye(result).errors, calculate_statistical_eye(config, stage).errors
    )


@pytest.mark.parametrize("tab", [0, 1])
def test_applying_a_preset_keeps_the_finished_eyes(win, monkeypatch, tab):
    table = win.pam4_preset_table if tab else win.nrz_preset_table
    (win.pam4_rx_view_combo if tab else win.rx_view_combo).setCurrentText(VIEWS["DFE"])
    table.show_table()
    _wait(table)
    eyes = list(table._eyes)
    monkeypatch.setattr(preset_table, "preset_statistical_eye", lambda result: pytest.fail("Calculated again"))
    for row in (7, 2):
        table.table.cellClicked.emit(row, 0)
        table.update_now()
        assert all(old is new for old, new in zip(eyes, table._eyes)) and not table.is_busy()


def test_target_changes_the_values_without_a_new_calculation(win):
    win.slider_noise["slider"].setValue(30)
    table = win.nrz_preset_table
    table.show_table()
    _wait(table)
    strict = _texts(table, 2)
    table.target_combo.setCurrentText("1e-4")
    assert not table.is_busy()
    for low, high in zip(strict, _texts(table, 2)):
        assert high != "closed" and (low == "closed" or float(low) < float(high))
    assert "Best at 1e-4: " in table.summary.text()


def test_changes_during_a_calculation_do_not_leave_old_values(win):
    table = win.nrz_preset_table
    table.show_table()
    assert table.is_busy() and "0 of 11 presets done" in table.summary.text()
    win.slider_noise["slider"].setValue(50)
    _wait(table)
    expected = compare_nrz_presets(win.nrz_config(), win.nrz_rx_stage())
    for eye, result in zip(table._eyes, expected):
        np.testing.assert_array_equal(eye.errors, preset_statistical_eye(result).errors)


@pytest.mark.parametrize("finish_first", [True, False])
def test_another_view_does_not_keep_the_eyes_of_the_old_one(win, finish_first):
    """The settings of a preset can be the same in both views, so only the stage tells them apart."""
    win.slider_ctle["slider"].setValue(200)
    win.rx_view_combo.setCurrentText(VIEWS["Channel"])
    table = win.nrz_preset_table
    table.show_table()
    if finish_first:
        _wait(table)
    old = list(table.results)
    win.rx_view_combo.setCurrentText(VIEWS["CTLE"])
    table.update_now()
    assert [result.config for result in table.results] == [result.config for result in old]
    _wait(table)
    for eye, result in list(zip(table._eyes, table.results))[:2]:
        np.testing.assert_array_equal(eye.errors, preset_statistical_eye(result).errors)


def test_equal_configs_mean_equal_sampling_phases():
    """Another pattern can move the PAM4 phase. Eyes of the old phase must then not be kept."""
    rng = np.random.default_rng(5)
    base = Pam4SimulationConfig(channel_alpha=0.05, jitter_rms=0.03, noise_rms=0.05)
    runs = [
        compare_pam4_presets(replace(base, symbols=rng.choice([-1, -1 / 3, 1 / 3, 1], 128))) for _ in range(4)
    ]
    pairs = [(first, second) for run in runs[1:] for first, second in zip(runs[0], run)]
    assert any(first.phase != second.phase for first, second in pairs)
    assert any(first.phase == second.phase for first, second in pairs)
    for first, second in pairs:
        assert (first.config == second.config) == (first.phase == second.phase)


def test_rows_fill_one_by_one_and_leave_the_selection_alone(win, monkeypatch):
    table = win.nrz_preset_table
    table.show_table()
    table.table.selectRow(8)
    seen = [_texts(table, 2).count("...")]
    draw = table._draw

    def draw_and_count():
        # Counted here, because a busy computer can finish two rows within one processEvents().
        draw()
        seen.append(_texts(table, 2).count("..."))

    monkeypatch.setattr(table, "_draw", draw_and_count)
    _wait(table)
    assert seen == list(range(11, -1, -1))
    assert table.table.currentRow() == 8


def test_failed_calculation_is_shown(win, monkeypatch):
    def fail_once(result):
        if result.preset == 4:
            raise ValueError("no luck")
        return preset_statistical_eye(result)

    monkeypatch.setattr(preset_table, "preset_statistical_eye", fail_once)
    table = win.nrz_preset_table
    table.show_table()
    _wait(table)
    assert [row for row, text in enumerate(_texts(table, 2)) if text == "failed"] == [4]
    assert table.table.item(4, 2).toolTip() == "ValueError: no luck"
    assert "Best at 1e-12: " in table.summary.text()


def test_closed_window_stops_after_the_running_preset(win):
    table = win.nrz_preset_table
    table.show_table()
    table.close()
    _wait(table)
    assert sum(eye is not None for eye in table._eyes) == 1
    table.show_table()
    _wait(table)
    assert all(eye is not None for eye in table._eyes)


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
    _wait(window.nrz_preset_table)
    qapp.processEvents()
    assert not window.nrz_preset_table.isVisible()


def test_patterns_with_one_kind_of_bit_do_not_fail():
    config = NrzSimulationConfig(symbols=np.ones(512))
    for stage in VIEWS:
        results = compare_nrz_presets(replace(config, noise_rms=0.01), stage)
        assert len(results) == 11 and all(np.isfinite(result.eye) for result in results)
