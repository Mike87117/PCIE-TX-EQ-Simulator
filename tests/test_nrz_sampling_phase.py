"""Manual NRZ sampling phase and the Auto button."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import LOSSLESS, REFLECTION
from pcie_eq.gui.constants import EYE_UI, SPB
from pcie_eq.metrics import calculate_nrz_eye_metrics, resolve_nrz_sampling_phase
from pcie_eq.patterns import generate_random_nrz_bits


SYMBOLS = 2 * generate_random_nrz_bits(200, seed=5) - 1


def _wave(shape):
    return (SYMBOLS[:, None] * shape).ravel()


def _triangle(peak):
    """A bit shape that reaches full height at one known phase."""
    return 1.0 - np.abs(np.arange(SPB) - peak) / SPB


@pytest.mark.parametrize("peak", [0, 5, 16, 27, 31])
def test_resolver_finds_a_known_best_phase(peak):
    assert resolve_nrz_sampling_phase(_wave(_triangle(peak)), SYMBOLS) == peak


def test_resolver_ties_prefer_the_middle_then_the_smaller_phase():
    assert resolve_nrz_sampling_phase(_wave(np.ones(SPB)), SYMBOLS) == 16
    assert resolve_nrz_sampling_phase(np.zeros(200 * SPB), SYMBOLS) == 16
    assert resolve_nrz_sampling_phase(np.array([]), np.array([])) == 16
    assert resolve_nrz_sampling_phase(_wave(np.maximum(_triangle(12), _triangle(20))), SYMBOLS) == 12


def test_resolver_rejects_a_wider_eye_that_shows_the_previous_bit():
    wave = _wave(np.full(SPB, 0.5))
    late = np.concatenate([[1.0], SYMBOLS[:-1]])
    for phase in range(4):
        wave[phase::SPB] = late
    assert calculate_nrz_eye_metrics(wave, sampling_phase=0)["eye_height"] == 2.0
    assert resolve_nrz_sampling_phase(wave, SYMBOLS) == 16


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
    """Eye height at every phase in the DFE view, which knows the sent bits."""
    heights = []
    for phase in range(SPB):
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
    symbols, samples = win.eye_curve.getOriginalDataset()
    shown = symbols < 60
    np.testing.assert_allclose(samples[shown], wave[symbols[shown].astype(int) * SPB + 28])
    assert not win.eye_sample_line.isVisible()


@pytest.mark.parametrize("model", ["Low-pass", LOSSLESS, REFLECTION])
@pytest.mark.parametrize("preset", ["Preset 4", "Preset 7"])
@pytest.mark.parametrize("ctle", [0, 500])
def test_auto_finds_the_largest_eye_without_errors(win, model, preset, ctle):
    win.preset_combo.setCurrentText(preset)
    win.channel_menu.combo.setCurrentText(model)
    win.slider_ctle["slider"].setValue(ctle)
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    heights = _eye_heights(win)
    win.btn_auto_phase.click()
    assert win.eye_metrics["eye_height"] == max(heights)
    assert win.slider_phase["slider"].value() == win.sampling_phase_current
    assert win.eye_metrics["error_count"] == 0


def test_auto_does_not_depend_on_the_previous_phase(win):
    results = set()
    for phase in (0, 16, 31):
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


@pytest.mark.parametrize("text, phase, shown", [("0.75", 24, "0.750"), ("0.76", 24, "0.750"), ("0", 0, "0.000"), ("5", 31, "0.969"), ("x", 16, "0.500")])
def test_phase_box(win, text, phase, shown):
    win.slider_phase["edit"].setText(text)
    win.on_rx_edit_change("phase")
    assert win.sampling_phase_current == phase
    assert win.slider_phase["edit"].text() == shown


def test_resets(win):
    original = win.eye_metrics
    for button, expected in ((win.btn_reset_channel, 5), (win.btn_reset_rx, 16), (win.btn_reset_all, 16)):
        win.slider_phase["slider"].setValue(5)
        button.click()
        assert win.sampling_phase_current == expected
    assert win.slider_phase["edit"].text() == "0.500"
    assert original.keys() == win.eye_metrics.keys()
