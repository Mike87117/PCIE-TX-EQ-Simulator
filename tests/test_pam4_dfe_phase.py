"""PAM4 sampling phase for the largest eye after the DFE."""

from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_pam4_dfe_taps, auto_receiver
from pcie_eq.crosstalk import NEAR_END, Crosstalk
from pcie_eq.dfe_phase import resolve_pam4_dfe_sampling_phase
from pcie_eq.eq_search import search_key
from pcie_eq.metrics import PAM4_JITTER_REACH
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_pam4_presets, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.tap_map import calculate_tap_map
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE

SPB = 32
SYMBOLS = np.random.RandomState(4).choice([-1.0, -1 / 3, 1 / 3, 1.0], 512)


def _config(preset="Q4", **settings):
    """With Q4, the best phase after the DFE is not the one after the CTLE."""
    cm2, cm1, cp1 = PCIE_GEN6_PRESET_TAP_TABLE[preset]
    return Pam4SimulationConfig(symbols=SYMBOLS, cm2=cm2, cm1=cm1, cp1=cp1, **settings)


def _height(config, phase, target=1e-6):
    eye = calculate_statistical_eye(config, "DFE", phase, only_sampling_point=True)
    return smallest_opening(eye, target).height


def _fixed_phase(monkeypatch, phase):
    monkeypatch.setattr("pcie_eq.pipeline.resolve_pam4_dfe_sampling_phase", lambda *args: phase)


@pytest.mark.parametrize("settings", [
    {"channel_alpha": 0.08},
    {"channel_alpha": 0.2},
    {"channel_alpha": 0.08, "jitter_rms": 0.02},
    {"channel_alpha": 0.05, "jitter_rms": 0.01, "ctle_gain": 0.3},
])
def test_phase_has_the_largest_eye_after_the_dfe(monkeypatch, settings):
    config = _config(**settings)
    tuned = auto_receiver(config, "DFE")
    chosen = run_simulation(tuned).t_center_phase
    after_ctle = run_simulation(config).t_center_phase
    heights = {}
    for phase in {chosen, after_ctle, *range(8, 47, 3)}:
        with monkeypatch.context() as patch:
            _fixed_phase(patch, phase)
            heights[phase] = _height(replace(config, dfe_taps=auto_pam4_dfe_taps(config)), phase)
    assert _height(tuned, chosen) == heights[chosen]
    assert heights[chosen] >= 0.97 * max(heights.values()) > 0.0
    assert heights[chosen] > 1.02 * heights[after_ctle]


def test_only_the_dfe_stage_has_the_new_phase():
    config = _config(channel_alpha=0.08)
    phases = {
        stage: run_simulation(replace(config, phase_stage=stage)).t_center_phase for stage in ("Channel", "CTLE", "DFE")
    }
    assert phases["Channel"] == phases["CTLE"] == run_simulation(config).t_center_phase != phases["DFE"]
    # All functions that measure after the DFE use it.
    assert compare_pam4_presets(config, "DFE")[4].phase == phases["DFE"]
    assert compare_pam4_presets(config, "CTLE")[4].phase == phases["CTLE"]
    preset = next(found for found in calculate_tap_map(config, "DFE", (1e-6,)) if found.preset == "Q4")
    assert preset.phase == phases["DFE"]


def test_phase_does_not_follow_taps_noise_and_crosstalk():
    config = _config(channel_alpha=0.08, phase_stage="DFE")
    phase = run_simulation(config).t_center_phase
    for change in (
        {"dfe_taps": [0.3, -0.2, 0.1]}, {"noise_rms": 0.05}, {"crosstalk": Crosstalk(NEAR_END, 0.1)}, {"old_phase": 3},
    ):
        assert run_simulation(replace(config, **change)).t_center_phase == phase


def test_auto_taps_belong_to_the_phase_of_the_dfe():
    config = _config(channel_alpha=0.08)
    taps = auto_pam4_dfe_taps(config)
    assert taps == auto_pam4_dfe_taps(replace(config, phase_stage="DFE"))
    # With them, the DFE removes the first three post-cursors of this phase.
    result = run_simulation(replace(config, phase_stage="DFE", dfe_taps=taps))
    fit = [np.dot(result.dfe_corrected_samples[20:480], SYMBOLS[20 - k:480 - k]) for k in range(4)]
    assert max(map(abs, fit[1:])) < 0.12 * fit[0]


def _wave(shape):
    return (SYMBOLS[:, None] * shape).ravel()


def test_jitter_keeps_the_distance_from_the_edge():
    shape = np.full(SPB, 0.2)
    shape[10:27] = 1.0
    shape[26] = 1.01
    wave = _wave(shape)

    def phase(reach):
        return resolve_pam4_dfe_sampling_phase(wave, SYMBOLS, reach / PAM4_JITTER_REACH / SPB)

    # The largest eye without jitter, then the phases nearest the middle whose whole range has large eyes.
    assert (phase(0), phase(5), phase(7), phase(8)) == (26, 16, 17, 18)


def test_all_movements_share_the_thresholds():
    """Every eye is open at every phase, but from phase 18 on at other voltages."""
    moved = (SYMBOLS[:, None] + np.where(np.arange(SPB) < 18, 0.0, 0.5)).ravel()
    assert resolve_pam4_dfe_sampling_phase(moved, SYMBOLS, 4 / PAM4_JITTER_REACH / SPB) == 13


def test_wrong_symbols_count_more_than_a_large_eye():
    wave = _wave(np.full(SPB, 0.1))
    wave[10::SPB] = 0.4 * SYMBOLS
    wave[20::SPB] = SYMBOLS
    is_top = np.flatnonzero(np.isclose(SYMBOLS, 1.0))
    wave[SPB * is_top[[10, 20, 30]] + 20] = -1.0
    assert resolve_pam4_dfe_sampling_phase(wave, SYMBOLS) == 10


@pytest.mark.parametrize("symbols", [np.ones(512), SYMBOLS[:10], SYMBOLS[:30], np.array([])])
def test_without_measurable_eyes_the_phase_is_the_middle(symbols):
    result = run_simulation(Pam4SimulationConfig(symbols=symbols, phase_stage="DFE", jitter_rms=0.02))
    assert result.t_center_phase == SPB // 2


def test_the_search_does_not_depend_on_the_view():
    config = _config()
    assert search_key(config, 1e-6) == search_key(replace(config, phase_stage="DFE"), 1e-6)


@pytest.fixture
def win():
    QApplication.instance() or QApplication([])
    window = PCIeTxEqSimulator()
    window.tabs.setCurrentWidget(window.pam4_tab)
    window.show()
    window.gen6_preset_combo.setCurrentText("Q4")
    yield window
    window.close()


def test_only_the_view_moves_the_phase(win):
    def show(index):
        win.pam4_rx_view_combo.setCurrentIndex(index)
        return win.pam4_t_center_phase

    after_ctle = show(1)
    assert show(0) == after_ctle != show(2)
    after_dfe = win.pam4_t_center_phase
    assert after_dfe == run_simulation(replace(win.pam4_config(), phase_stage="DFE")).t_center_phase
    for value in (100, 300, -200):
        win.pam4_slider_dfe[0]["slider"].setValue(value)
        assert win.pam4_dfe_taps_current[0] != 0.0 and win.pam4_t_center_phase == after_dfe
    win.btn_pam4_auto_dfe.click()
    assert win.pam4_t_center_phase == after_dfe and show(1) == after_ctle
    # Auto DFE gives the same taps from every view.
    taps = list(win.pam4_dfe_taps_current)
    win.btn_pam4_auto_dfe.click()
    assert win.pam4_dfe_taps_current == taps and win.pam4_t_center_phase == after_dfe


def test_a_found_setting_stays_in_use_in_every_view(win):
    win.btn_pam4_auto_dfe.click()
    result = compare_pam4_presets(win.pam4_config(), "DFE")[4]
    for index in range(3):
        win.pam4_rx_view_combo.setCurrentIndex(index)
        assert win.is_found_pam4_eq_in_use(result)
    win.pam4_slider_dfe[0]["slider"].setValue(300)
    assert not win.is_found_pam4_eq_in_use(result)
