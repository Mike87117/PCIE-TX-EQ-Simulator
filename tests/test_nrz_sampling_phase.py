"""Manual NRZ sampling phase and the Auto button."""

import sys
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_dfe_taps
from pcie_eq.gui.channel_menu import LOSSLESS, REFLECTION
from pcie_eq.gui.constants import EYE_UI, SPB
from pcie_eq.metrics import calculate_nrz_eye_metrics, resolve_nrz_sampling_phase
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation
from pcie_eq.sampling import sampling_phase_count


SYMBOLS = 2 * generate_random_nrz_bits(200, seed=5) - 1


def _wave(shape):
    return (SYMBOLS[:, None] * shape).ravel()


def _triangle(peak):
    """A bit shape that reaches full height at one known phase."""
    return 1.0 - np.abs(np.arange(SPB) - peak) / SPB


@pytest.mark.parametrize("peak", [0, 5, 16, 27, 31])
def test_resolver_finds_a_known_best_phase(peak):
    assert resolve_nrz_sampling_phase(_wave(_triangle(peak)), SYMBOLS) == peak


@pytest.mark.parametrize("delay", [8, 16, 20])
def test_resolver_follows_a_delay_past_the_end_of_the_bit(delay):
    wave = np.concatenate([np.zeros(delay), _wave(_triangle(27))])[:SYMBOLS.size * SPB]
    assert resolve_nrz_sampling_phase(wave, SYMBOLS) == 27 + delay
    metrics = calculate_nrz_eye_metrics(wave, sampling_phase=27 + delay, symbols=SYMBOLS)
    assert metrics["eye_height"] == pytest.approx(2.0)


def test_resolver_prefers_few_errors_over_a_large_eye():
    """The height ignores the worst 5% of the samples. At phase 20 the eye is larger, but 3 bits are wrong."""
    wave = _wave(np.full(SPB, 0.1))
    wave[10::SPB] = 0.4 * SYMBOLS
    wave[20::SPB] = SYMBOLS
    wave[SPB * np.array([30, 80, 130]) + 20] *= -1
    assert calculate_nrz_eye_metrics(wave, sampling_phase=20, symbols=SYMBOLS)["eye_height"] == 2.0
    assert resolve_nrz_sampling_phase(wave, SYMBOLS) == 10


def test_wrong_bits_within_the_reach_of_the_jitter_count():
    """The height is the same everywhere, but 3 bits are wrong at phase 18."""
    wave = _wave(np.ones(SPB))
    wave[SPB * np.array([30, 80, 130]) + 18] *= -1
    assert resolve_nrz_sampling_phase(wave, SYMBOLS) == 16
    assert resolve_nrz_sampling_phase(wave, SYMBOLS, reach=3) == 14


def test_a_missing_last_sample_is_no_advantage():
    """If every decision is wrong, a late phase has one bit less, but not a lower error rate."""
    assert resolve_nrz_sampling_phase(-_wave(np.ones(SPB)), SYMBOLS) >= SPB
    constant = np.full(SYMBOLS.size * SPB, 0.5) * np.where(SYMBOLS[-1] > 0, -1, 1)
    assert resolve_nrz_sampling_phase(constant, SYMBOLS) == 16


def test_resolver_ties_prefer_the_middle_then_the_smaller_phase():
    assert resolve_nrz_sampling_phase(_wave(np.ones(SPB)), SYMBOLS) == 16
    assert resolve_nrz_sampling_phase(np.zeros(200 * SPB), SYMBOLS) == 16
    assert resolve_nrz_sampling_phase(np.array([]), np.array([])) == 16
    assert resolve_nrz_sampling_phase(_wave(np.maximum(_triangle(12), _triangle(20))), SYMBOLS) == 12


def test_resolver_rejects_a_wider_eye_that_shows_the_previous_bit():
    """The same samples are correct 1 UI later, where they belong to the next bit period."""
    wave = _wave(np.full(SPB, 0.5))
    late = np.concatenate([[1.0], SYMBOLS[:-1]])
    for phase in range(4):
        wave[phase::SPB] = late
    assert calculate_nrz_eye_metrics(wave, sampling_phase=0)["eye_height"] == 2.0
    assert resolve_nrz_sampling_phase(wave, SYMBOLS) == SPB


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
    yield window
    window.close()


def _eye_heights(win):
    """The shown eye height at every phase."""
    heights = []
    for phase in range(sampling_phase_count(SPB)):
        win.slider_phase["slider"].setValue(phase)
        heights.append(win.eye_metrics["eye_height"])
    return heights


def test_default_phase_is_the_middle(win):
    assert win.sampling_phase_current == 16
    assert win.slider_phase["edit"].text() == "0.500"


def test_every_view_uses_the_selected_phase(win):
    win.channel_menu.chart_button.click()
    summary = win.channel_menu._chart.cursor_summary.text()
    win.slider_phase["slider"].setValue(28)
    assert win.channel_menu._chart.cursor_summary.text() != summary
    wave = win.ch_curve.getOriginalDataset()[1]

    trace = win.eye_curve.getOriginalDataset()[1].reshape(-1, EYE_UI * SPB + 1)
    np.testing.assert_array_equal(trace[0][:-1], wave[19 * SPB + 28:21 * SPB + 28])
    assert win.eye_sample_line.isVisible() and win.eye_sample_line.value() == 1.0

    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    time, samples = win.dfe_plot.before.getOriginalDataset()
    np.testing.assert_allclose(time % 1.0, 28 / SPB)
    np.testing.assert_allclose(samples, wave[time.astype(int) * SPB + 28])
    assert not win.eye_sample_line.isVisible()


@pytest.mark.parametrize("model", ["Low-pass", LOSSLESS, REFLECTION])
@pytest.mark.parametrize("preset", ["Preset 4", "Preset 7"])
@pytest.mark.parametrize("ctle", [0, 500])
def test_auto_finds_the_largest_eye_without_errors(win, model, preset, ctle):
    win.preset_combo.setCurrentText(preset)
    win.channel_menu.combo.setCurrentText(model)
    win.slider_ctle["slider"].setValue(ctle)
    win.rx_view_combo.setCurrentText("CTLE")
    heights = _eye_heights(win)
    win.btn_auto_phase.click()
    assert win.eye_metrics["eye_height"] == max(heights)
    assert win.slider_phase["slider"].value() == win.sampling_phase_current
    result = run_simulation(win.nrz_config())
    np.testing.assert_array_equal(result.dfe_decisions[20:], win.symbols[20:len(result.dfe_decisions)])


def test_every_part_uses_a_phase_after_the_bit(win):
    """Preset 7 has its largest eye after the end of the bit. The last bit then has no sample."""
    win.preset_combo.setCurrentText("Preset 7")
    win.btn_auto_phase.click()
    phase = win.sampling_phase_current
    assert SPB <= phase < sampling_phase_count(SPB)
    assert win.slider_phase["edit"].text() == f"{phase / SPB:.3f}"
    config = win.nrz_config()
    result, index = run_simulation(config), SPB * np.arange(len(config.symbols) - 1) + phase
    np.testing.assert_array_equal(result.dfe_input_samples, result.ctle_wave[index])
    assert len(result.dfe_decisions) == index.size
    np.testing.assert_array_equal(result.dfe_decisions[20:], config.symbols[20:-1])
    trace = win.eye_curve.getOriginalDataset()[1].reshape(-1, EYE_UI * SPB + 1)
    assert trace[0][SPB] == result.ch_wave[20 * SPB + phase]

    inside = replace(config, sampling_phase=SPB - 1)
    assert result.channel_eye_metrics["eye_height"] > run_simulation(inside).channel_eye_metrics["eye_height"]
    taps = auto_dfe_taps(config)
    improved = run_simulation(replace(config, dfe_taps=taps))
    assert improved.dfe_eye_metrics["eye_height"] >= result.dfe_eye_metrics["eye_height"] - 0.02


def test_auto_does_not_depend_on_the_previous_phase(win):
    results = set()
    for phase in (0, 16, 31, 47):
        win.slider_phase["slider"].setValue(phase)
        win.btn_auto_phase.click()
        results.add(win.sampling_phase_current)
    assert len(results) == 1


def test_auto_dfe_uses_the_selected_phase(win):
    win.preset_combo.setCurrentText("Preset 4")
    win.btn_auto_dfe.click()
    middle = win.dfe_tap1_current
    win.slider_phase["slider"].setValue(28)
    win.btn_auto_dfe.click()
    assert win.sampling_phase_current == 28
    assert abs(win.dfe_tap1_current) < abs(middle)


@pytest.mark.parametrize("text, phase, shown", [("0.75", 24, "0.750"), ("0.76", 24, "0.750"), ("0", 0, "0.000"), ("1", 32, "1.000"), ("5", 47, "1.469"), ("x", 16, "0.500")])
def test_phase_box(win, text, phase, shown):
    win.slider_phase["edit"].setText(text)
    win.on_rx_edit_change("phase")
    assert win.sampling_phase_current == phase
    assert win.slider_phase["edit"].text() == shown


def test_resets(win):
    original = win.eye_metrics
    for action, expected in ((win.action_reset_channel, 5), (win.action_reset_rx, 16), (win.action_reset_all, 16)):
        win.slider_phase["slider"].setValue(5)
        action.trigger()
        assert win.sampling_phase_current == expected
    assert win.slider_phase["edit"].text() == "0.500"
    assert original.keys() == win.eye_metrics.keys()
