"""The automatic NRZ sampling phase for the DFE view."""

from dataclasses import replace

import numpy as np
import pytest

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_dfe_taps, auto_receiver, auto_sampling_phase
from pcie_eq.crosstalk import NEAR_END, Crosstalk
from pcie_eq.cursors import tune_dfe_taps
from pcie_eq.dfe_phase import resolve_dfe_sampling_phase
from pcie_eq.metrics import NRZ_JITTER_REACH, nrz_eye_height
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_nrz_presets, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.tx_eq import resolve_nrz_preset

SPB = 32
SYMBOLS = 2.0 * np.random.RandomState(4).randint(0, 2, 512) - 1


def _config(preset, **settings):
    _, _, pre_db, de_db = resolve_nrz_preset(preset)
    return NrzSimulationConfig(symbols=SYMBOLS, pre_db=pre_db, de_db=de_db, **settings)


def _wave(shape, tail=0.0):
    """Every bit has this shape, and leaves a part of it in the next bit."""
    earlier = np.concatenate([[0.0], SYMBOLS[:-1]])
    return ((SYMBOLS + tail * earlier)[:, None] * shape).ravel()


# ---------- Known waveforms ----------

def test_the_largest_eye_after_the_dfe_wins():
    """A long tail of the previous bit closes the early phases before the DFE, but the DFE removes it."""
    early, late = np.arange(SPB) < 16, np.arange(SPB) >= 16
    wave = _wave(np.where(early, 1.0, 0.0), tail=0.45) + _wave(np.where(late, 0.8, 0.0))
    # Before the DFE, the late half is larger: 0.8 instead of 0.55.
    assert resolve_dfe_sampling_phase(wave, SYMBOLS) == 15


def test_the_tap_limit_counts():
    early, late = np.arange(SPB) < 16, np.arange(SPB) >= 16
    wave = _wave(np.where(early, 1.0, 0.0), tail=0.8) + _wave(np.where(late, 0.8, 0.0))
    # The DFE can remove only 0.5 of the 0.8, which leaves 0.7.
    assert resolve_dfe_sampling_phase(wave, SYMBOLS) == 16


def test_ties_prefer_the_middle():
    assert resolve_dfe_sampling_phase(_wave(np.ones(SPB)), SYMBOLS) == 16


def test_the_eye_has_to_be_open_as_far_as_the_jitter_reaches():
    """A narrow high part is the best phase only while the jitter stays inside it."""
    shape = np.full(SPB, 0.5)
    shape[20:27] = 1.0
    wave = _wave(shape)
    assert 20 <= resolve_dfe_sampling_phase(wave, SYMBOLS) < 27
    assert resolve_dfe_sampling_phase(wave, SYMBOLS, jitter_rms=3 / SPB / NRZ_JITTER_REACH) == 23
    # 10 samples to both sides stay inside the bit only from phase 10 to 21.
    assert 10 <= resolve_dfe_sampling_phase(wave, SYMBOLS, jitter_rms=10 / SPB / NRZ_JITTER_REACH) <= 21


def test_wrong_bits_are_never_preferred():
    """One wrong bit in 512 does not change the height, which leaves out the worst 5%."""
    shape = np.where(np.arange(SPB) < 16, 1.0, 0.6)
    wave = _wave(shape)
    wave[100 * SPB:100 * SPB + 16] *= -1
    assert resolve_dfe_sampling_phase(wave, SYMBOLS) == 16


# ---------- Program ----------

def _height(config, target):
    return smallest_opening(calculate_statistical_eye(config, "DFE", only_sampling_point=True), target).height


def _with_taps(config, phase):
    config = replace(config, sampling_phase=phase)
    return replace(config, dfe_taps=auto_dfe_taps(config))


@pytest.mark.parametrize("jitter_rms", [0.0, 0.01, 0.02, 0.03])
@pytest.mark.parametrize("preset, channel_alpha, ctle_gain", [(0, 0.08, 0.0), (1, 0.05, 0.3), (4, 0.03, 0.0), (7, 0.08, 0.7)])
def test_the_phase_is_almost_the_best_at_a_low_error_rate(preset, channel_alpha, ctle_gain, jitter_rms):
    config = _config(preset, channel_alpha=channel_alpha, ctle_gain=ctle_gain, jitter_rms=jitter_rms, noise_rms=0.005)
    best = max(_height(_with_taps(config, phase), 1e-12) for phase in range(10, 40, 3))
    assert _height(auto_receiver(config, "DFE"), 1e-12) >= 0.85 * best > 0.0
    after_ctle = _with_taps(config, auto_sampling_phase(config))
    assert _height(auto_receiver(config, "DFE"), 1e-12) >= 0.97 * _height(after_ctle, 1e-12)


def test_what_does_not_count():
    config = _config(0, jitter_rms=0.01)
    phase = auto_sampling_phase(config, "DFE")
    for change in (
        {"noise_rms": 0.05}, {"crosstalk": Crosstalk(NEAR_END, 0.05)}, {"symbols": -SYMBOLS[::-1]},
        {"dfe_taps": [0.3, 0.1, 0.0]}, {"sampling_phase": 3}, {"impairment_seed": 9},
    ):
        assert auto_sampling_phase(replace(config, **change), "DFE") == phase
    assert auto_sampling_phase(replace(config, jitter_rms=0.04), "DFE") < phase


def test_the_random_jitter_of_the_simulation_does_not_count():
    config = _config(1, jitter_rms=0.03, channel_alpha=0.05)
    assert len({auto_sampling_phase(replace(config, impairment_seed=seed), "DFE") for seed in range(12)}) == 1


@pytest.mark.parametrize("preset, channel_alpha, ctle_gain", [(9, 0.05, 0.0), (7, 0.02, 0.0), (5, 0.2, 0.7)])
def test_no_phase_is_better_with_exactly_tuned_taps(preset, channel_alpha, ctle_gain):
    """Checked with tune_dfe_taps(), which has smaller steps, on the same bits."""
    symbols = 2.0 * generate_random_nrz_bits(512, seed=99) - 1
    config = replace(_config(preset, channel_alpha=channel_alpha, ctle_gain=ctle_gain), symbols=symbols)
    wave = run_simulation(config).ctle_wave
    heights = []
    for phase in range(48):
        samples = wave[phase::SPB]
        taps = tune_dfe_taps(samples, symbols, _with_taps(config, phase).dfe_taps)
        after = samples[20:] - sum(tap * symbols[19 - k:len(samples) - 1 - k] for k, tap in enumerate(taps))
        heights.append(nrz_eye_height(after, symbols[20:len(samples)]))
    assert heights[resolve_dfe_sampling_phase(wave, symbols)] >= max(heights) - 0.01


def test_strong_jitter_gives_a_valid_phase():
    assert 0 <= auto_sampling_phase(_config(9, jitter_rms=0.1, channel_alpha=0.01), "DFE") < 48


def test_presets_use_the_phase_of_the_measured_stage():
    config = _config(0)
    for stage in ("Channel", "CTLE", "DFE"):
        for result in compare_nrz_presets(config, stage)[:2]:
            assert result.phase == auto_sampling_phase(_config(result.preset), stage)
    assert auto_sampling_phase(config, "Channel") == auto_sampling_phase(config, "CTLE") != auto_sampling_phase(config, "DFE")


# ---------- Window ----------

@pytest.fixture
def win():
    window = PCIeTxEqSimulator()
    window.show()
    yield window
    window.close()


def _taps(win):
    return [win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current]


def test_auto_sets_the_taps_too_only_in_the_dfe_view(win):
    win.preset_combo.setCurrentText("Preset 0")
    win.btn_auto_phase.click()
    assert win.sampling_phase_current == auto_sampling_phase(win.nrz_config()) and _taps(win) == [0.0, 0.0, 0.0]
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    win.phase_hint.check()
    assert win.phase_hint.is_marked()
    before = win.eye_metrics["eye_height"]
    win.btn_auto_phase.click()
    tuned = auto_receiver(win.nrz_config(), "DFE")
    assert win.sampling_phase_current == tuned.sampling_phase and _taps(win) == list(tuned.dfe_taps) != [0.0, 0.0, 0.0]
    assert win.eye_metrics["eye_height"] > before
    for hint in (win.phase_hint, win.dfe_hint):
        hint.check()
        assert not hint.is_marked()
    # The taps and the phase are one step.
    win.undo_history.undo()
    assert _taps(win) == [0.0, 0.0, 0.0]


def test_hint_judges_the_phase_after_the_dfe(win):
    win.preset_combo.setCurrentText("Preset 0")
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    win.slider_phase["slider"].setValue(16)
    win.phase_hint.check()
    assert not win.phase_hint.is_marked()
    win.slider_phase["slider"].setValue(1)
    win.phase_hint.check()
    assert win.phase_hint.is_marked() and "a DFE with Auto taps" in win.btn_auto_phase.toolTip()
    best = float(win.btn_auto_phase.toolTip().split("where it is ")[1].split(".\n")[0])
    win.btn_auto_phase.click()
    assert win.eye_metrics["eye_height"] == pytest.approx(best, abs=0.006)
