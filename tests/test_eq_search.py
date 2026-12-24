"""Search for the best preset and CTLE setting: calculation, window, and applying a result."""

import ast
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import eq_search
from pcie_eq.eq_search import KEPT, SIMPLIFIED_BOOSTS, ctle_choices, search_equalization, search_key
from pcie_eq.gui import eq_search_window
from pcie_eq.gui.background_job import Stopped
from pcie_eq.gui.channel_menu import build_reflection_channel
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.preset_compare import (
    compare_nrz_presets, compare_pam4_presets, preset_statistical_eye, smallest_opening, statistical_config,
)
from pcie_eq.reference_ctle import ReferenceCtle, adc_steps
from pcie_eq.statistical_eye import calculate_statistical_eye

RNG = np.random.default_rng(8)
NRZ = NrzSimulationConfig(
    symbols=RNG.choice([-1.0, 1.0], 512), channel=build_reflection_channel(0.08, 0.3, 60),
    noise_rms=0.01, jitter_rms=0.01, reference_ctle=ReferenceCtle("16 GT/s", -6),
)
PAM4 = Pam4SimulationConfig(
    symbols=RNG.choice([-1.0, -1 / 3, 1 / 3, 1.0], 512), channel_alpha=0.05, noise_rms=0.01,
)


def _wait(window):
    end = time.monotonic() + 100
    while window.is_busy():
        assert time.monotonic() < end, "The search did not finish."
        QApplication.processEvents()
        time.sleep(0.002)


@pytest.fixture
def win(monkeypatch):
    # A few settings are enough for the window, and much faster.
    monkeypatch.setattr(eq_search, "SIMPLIFIED_BOOSTS", (0.3, 0.7))
    monkeypatch.setattr(eq_search, "KEPT", 3)
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()


def _open(win, tab=0):
    win.tabs.setCurrentIndex(tab)
    win.action_find_best_eq.trigger()
    return win.pam4_eq_search if tab else win.nrz_eq_search


# ---------- Calculation ----------

def test_core_has_no_gui_imports():
    tree = ast.parse(Path(eq_search.__file__).read_text(encoding="utf-8"))
    names = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not any("gui" in name or "PyQt" in name for name in names)


@pytest.mark.parametrize("config, target", [(NRZ, 1e-12), (PAM4, 1e-6)], ids=["NRZ", "PAM4"])
@pytest.mark.parametrize("stage", ["CTLE", "DFE"])
def test_height_at_the_sampling_point_alone_equals_the_whole_eye(config, target, stage):
    compare = compare_nrz_presets if config is NRZ else compare_pam4_presets
    for result in compare(config, stage)[::4]:
        fast = calculate_statistical_eye(result.config, stage, result.phase, only_sampling_point=True)
        assert fast.offset_ui.tolist() == [0.0]
        short, whole = smallest_opening(fast, target), smallest_opening(preset_statistical_eye(result), target)
        assert short.height == pytest.approx(whole.height, abs=0.001)
        assert short.width_ui == 0.0


def test_result_is_the_best_of_all_combinations(monkeypatch):
    """Against the slow way: the whole statistical eye of every combination."""
    monkeypatch.setattr(eq_search, "adc_steps", lambda rate: (-10, -8, -6))
    config = replace(NRZ, reference_ctle=ReferenceCtle("16 GT/s", -9), jitter_rms=0.0)
    everything = {}
    for choice in ctle_choices(config):
        for result in compare_nrz_presets(choice, "DFE"):
            opening = smallest_opening(preset_statistical_eye(result), 1e-12)
            everything[result.preset, choice.reference_ctle.adc_db] = opening
    assert len(everything) == 11 * 3
    expected = sorted(everything, key=lambda key: -everything[key].height)[:KEPT]
    found = search_equalization(config, 1e-12)
    assert [(item.result.preset, item.result.config.reference_ctle.adc_db) for item in found] == expected
    assert [item.opening for item in found] == [everything[key] for key in expected]
    assert found[0].opening.height > 0.0


def test_closed_eyes_are_ordered_by_their_error_rate():
    config = replace(PAM4, noise_rms=0.2, reference_ctle=ReferenceCtle("64 GT/s", -5))
    found = search_equalization(config, 1e-12)
    rates = [item.opening.error_rate for item in found]
    assert all(item.opening.height == 0.0 for item in found)
    assert rates == sorted(rates) and rates[0] < rates[-1]
    assert all(item.result.dfe_taps is not None and item.result.stage == "DFE" for item in found)


def test_choices_cover_the_selected_ctle_type():
    assert [choice.ctle_gain for choice in ctle_choices(PAM4)] == list(SIMPLIFIED_BOOSTS)
    assert SIMPLIFIED_BOOSTS[0] == 0.0 and SIMPLIFIED_BOOSTS[-1] == 1.0
    assert [choice.reference_ctle.adc_db for choice in ctle_choices(NRZ)] == list(adc_steps("16 GT/s"))


def test_key_ignores_only_what_the_search_chooses():
    key = search_key(NRZ, 1e-12)
    same = replace(
        NRZ, pre_db=3.0, de_db=-6.0, ctle_gain=0.4, dfe_taps=[0.1, 0.0, 0.0], sampling_phase=20,
        reference_ctle=ReferenceCtle("16 GT/s", -10),
    )
    assert search_key(same, 1e-12) == key
    others = [
        replace(NRZ, noise_rms=0.02), replace(NRZ, jitter_rms=0.02), replace(NRZ, symbols=-NRZ.symbols),
        replace(NRZ, channel=None), replace(NRZ, reference_ctle=None),
        replace(NRZ, reference_ctle=ReferenceCtle("32 GT/s", -6)),
    ]
    assert all(search_key(other, 1e-12) != key for other in others)
    assert search_key(NRZ, 1e-9) != key
    pam4 = replace(PAM4, cm2=0.04, cm1=-0.1, cp1=-0.1, ctle_gain=0.4, dfe_taps=[0.1, 0.0, 0.0])
    assert search_key(pam4, 1e-6) == search_key(PAM4, 1e-6)


# ---------- Window ----------

@pytest.mark.parametrize("tab", [0, 1])
@pytest.mark.parametrize("ctle", ["simplified", "reference"])
@pytest.mark.parametrize("view", ["Channel (Before RX EQ)", "CTLE"])
def test_applied_setting_gives_the_values_in_the_table(win, monkeypatch, tab, ctle, view):
    monkeypatch.setattr(eq_search, "adc_steps", lambda rate: (-7, -5))
    menu = win.pam4_ctle_menu if tab else win.ctle_menu
    if ctle == "reference":
        channel_menu = win.pam4_channel_menu if tab else win.channel_menu
        channel_menu.rate_combo.setCurrentText("64 GT/s" if tab else "32 GT/s")
        menu.combo.setCurrentIndex(1)
    view_combo = win.pam4_rx_view_combo if tab else win.rx_view_combo
    view_combo.setCurrentText(view)
    window = _open(win, tab)
    _wait(window)
    assert window.summary.text().startswith("Measured after: DFE\nBest at ")
    assert window.table.rowCount() == 3 and window.table.columnCount() == 9
    for row in (2, 0):
        window.table.cellClicked.emit(row, 0)
        result = window.found[row].result
        assert "DFE" in view_combo.currentText()
        assert (win.gen6_preset_current if tab else win.current_preset) == (
            result.preset if tab else f"Preset {result.preset}"
        )
        assert menu.is_reference == (ctle == "reference")
        config = win.pam4_config() if tab else win.nrz_config()
        phase = win.pam4_t_center_phase if tab else win.sampling_phase_current
        assert statistical_config(config, "DFE", phase) == result.config
        eye = calculate_statistical_eye(config, "DFE", phase)
        assert smallest_opening(eye, 1e-6 if tab else 1e-12) == window.found[row].opening
        assert window.table.item(row, 6).text() == f"{result.errors} of {result.measured}"
        assert (win.pam4_eye_metrics["minimum_eye"] if tab else win.eye_metrics["eye_height"]) == result.eye
        # The results stay valid, and the row in use is selected.
        assert window.table.isEnabled() and not window.is_busy() and window.table.currentRow() == row
        # Another view has another phase, but the same settings are in use.
        found_view = view_combo.currentIndex()
        view_combo.setCurrentIndex(1)
        QApplication.processEvents()
        assert window.table.isEnabled() and not window.is_busy() and window.table.currentRow() == row
        view_combo.setCurrentIndex(found_view)


def test_applying_is_one_undo_step(win):
    window = _open(win)
    _wait(window)
    win.undo_history.record()
    before = win.current_preset, win.ctle_boost_current, win.sampling_phase_current, win.rx_view_mode
    window.table.cellClicked.emit(0, 0)
    after = win.current_preset, win.ctle_boost_current, win.sampling_phase_current, win.rx_view_mode
    assert after != before
    win.action_undo.trigger()
    assert (win.current_preset, win.ctle_boost_current, win.sampling_phase_current, win.rx_view_mode) == before


def test_changed_settings_block_old_results_until_they_return(win):
    window = _open(win)
    _wait(window)
    summary = window.summary.text()
    win.slider_noise["slider"].setValue(20)
    assert not window.table.isEnabled() and "Press Search Again" in window.summary.text()
    win.slider_noise["slider"].setValue(0)
    assert window.table.isEnabled() and window.summary.text() == summary
    win.slider_noise["slider"].setValue(20)
    window.search_button.click()
    _wait(window)
    assert window.table.isEnabled() and window.summary.text() != summary
    # Values that the search chooses do not matter.
    win.slider_dfe2["slider"].setValue(50)
    assert window.table.isEnabled() and not window.table.selectionModel().selectedRows()


def test_change_during_a_search_stops_it(win):
    window = _open(win)
    search = window._search
    assert window.is_busy() and window.progress.isVisible()
    win.slider_noise["slider"].setValue(20)
    assert search.is_stopped and not window.is_busy() and not window.progress.isVisible()
    assert isinstance(search.future.exception(timeout=60), Stopped)
    assert window.found == [] and "Press Search Again" in window.summary.text()


def test_new_target_starts_a_new_search(win):
    win.slider_noise["slider"].setValue(20)
    window = _open(win)
    _wait(window)
    strict = window.found[0].opening.height
    window.target_combo.setCurrentText("1e-4")
    assert window.is_busy()
    _wait(window)
    assert window.found[0].opening.height > strict
    assert "Best at 1e-4: " in window.summary.text()


def test_reopening_keeps_valid_results_and_repeats_old_ones(win):
    window = _open(win)
    _wait(window)
    found = window.found
    window.close()
    win.action_find_best_eq.trigger()
    assert window.found is found and not window.is_busy()
    window.close()
    win.slider_noise["slider"].setValue(20)
    win.action_find_best_eq.trigger()
    assert window.is_busy()


def test_main_window_stops_the_search(win):
    window = _open(win)
    search = window._search
    win.close()
    QApplication.processEvents()
    assert not window.isVisible() and search.is_stopped and not window.is_busy()


def test_failed_search_is_shown(win, monkeypatch):
    def fail(*_args):
        raise ValueError("no luck")

    monkeypatch.setattr(eq_search_window, "search_equalization", fail)
    window = _open(win)
    _wait(window)
    assert window.summary.text() == "ValueError: no luck"
    assert window.table.rowCount() == 0 and not window.progress.isVisible()
