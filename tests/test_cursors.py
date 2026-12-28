"""Pulse cursors, the cursor chart, and the Auto DFE button."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_response import measure_channel_response
from pcie_eq.cursors import apply_dfe_to_cursors, ideal_dfe_taps, measure_cursors, nrz_tx_taps, pam4_tx_taps, tune_dfe_taps
from pcie_eq.gui.channel_menu import LOSSLESS, REFLECTION, build_reflection_channel
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits, generate_random_pam4_symbols
from pcie_eq.pipeline import run_simulation

SPB = 32
LOWPASS = ChannelConfig(mode="legacy_lowpass", alpha=0.08)
ECHO = build_reflection_channel(0.08, 0.2, 3 * SPB)


def _regression(samples, symbols, pre=3, post=20):
    """Independent estimate: least-squares fit of the samples to the known symbols."""
    offsets = range(-pre, post + 1)
    n = np.arange(40, len(symbols) - pre)
    matrix = np.stack([symbols[n - k] for k in offsets], axis=1)
    return dict(zip(offsets, np.linalg.lstsq(matrix, samples[n], rcond=None)[0]))


def test_lossless_channel_has_only_the_main_cursor():
    cursors = measure_cursors(measure_channel_response(ChannelConfig(mode="none")), {0: 1.0}, 16)
    assert cursors[0] == 1.0
    assert not any(value for k, value in cursors.items() if k)


def test_lowpass_cursors_match_the_analytic_formula():
    decay = 0.92
    cursors = measure_cursors(measure_channel_response(LOWPASS), {0: 1.0}, 16)
    assert cursors[0] == pytest.approx(1 - decay ** 17)
    for k in range(1, 6):
        assert cursors[k] == pytest.approx(decay ** (32 * k - 15) * (1 - decay ** 32))
    assert cursors[-1] == 0.0


def test_echo_appears_at_its_delay():
    plain = measure_cursors(measure_channel_response(LOWPASS), {0: 1.0}, 16)
    echo = measure_cursors(measure_channel_response(ECHO), {0: 1.0}, 16)
    for k in range(-3, 12):
        assert echo[k] == pytest.approx(plain[k] + 0.2 * plain[k - 3], abs=1e-5)


@pytest.mark.parametrize("channel", [LOWPASS, ECHO], ids=["lowpass", "echo"])
@pytest.mark.parametrize("pre_db, de_db, ctle", [(0.0, 0.0, 0.0), (1.5, -3.5, 0.0), (3.5, -6.0, 0.5)])
def test_nrz_cursors_match_simulated_samples(channel, pre_db, de_db, ctle):
    symbols = 2 * generate_random_nrz_bits(4000, seed=1) - 1
    result = run_simulation(NrzSimulationConfig(symbols=symbols, pre_db=pre_db, de_db=de_db, ctle_gain=ctle, channel=channel))
    cursors = measure_cursors(measure_channel_response(channel), nrz_tx_taps(pre_db, de_db), 16, SPB, ctle)
    # The fit is exact without TX EQ. Otherwise the finite random sample adds a small error.
    tolerance = 1e-6 if pre_db == de_db == 0 else 0.004
    for k, value in _regression(result.dfe_input_samples, symbols).items():
        assert cursors[k] == pytest.approx(value, abs=tolerance), k


def test_pam4_cursors_match_simulated_samples():
    symbols = generate_random_pam4_symbols(1000, seed=1)
    result = run_simulation(Pam4SimulationConfig(symbols=symbols, cm2=0.042, cm1=-0.125, cp1=-0.1, channel=ECHO))
    phase = result.t_center_phase
    cursors = measure_cursors(measure_channel_response(ECHO), pam4_tx_taps(0.042, -0.125, -0.1), phase)
    for k, value in _regression(result.ch_wave[phase::SPB], symbols).items():
        assert cursors[k] == pytest.approx(value, abs=1e-6), k


def test_dfe_removes_the_first_three_post_cursors_within_its_limit():
    cursors = {-1: 0.1, 0: 1.0, 1: 0.3, 2: -0.7, 3: 0.2, 4: 0.05}
    taps = ideal_dfe_taps(cursors)
    assert taps == [0.3, -0.5, 0.2]
    after = apply_dfe_to_cursors(cursors, taps)
    assert after == pytest.approx({-1: 0.1, 0: 1.0, 1: 0.0, 2: -0.2, 3: 0.0, 4: 0.05})


def test_tuning_beats_plain_cursor_taps_when_they_shrink_the_eye():
    """Preset 9 without channel loss has a perfect eye that the cursor taps would reduce."""
    def eye(seed, taps):
        symbols = 2 * generate_random_nrz_bits(512, seed=seed) - 1
        config = NrzSimulationConfig(symbols=symbols, pre_db=3.5, de_db=0.0, channel=ChannelConfig(mode="none"), dfe_taps=taps)
        result = run_simulation(config)
        return result.dfe_eye_metrics["eye_height"], result.dfe_input_samples, symbols

    response = measure_channel_response(ChannelConfig(mode="none"))
    plain = ideal_dfe_taps(measure_cursors(response, nrz_tx_taps(3.5, 0.0), 16))
    off, samples, symbols = eye(1, [0.0, 0.0, 0.0])
    tuned = tune_dfe_taps(samples, symbols, plain)
    assert eye(2, plain)[0] < off - 0.1
    assert eye(2, tuned)[0] == pytest.approx(off)
    assert max(map(abs, tuned)) <= 0.5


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


@pytest.mark.parametrize("model", ["Low-pass", LOSSLESS, REFLECTION])
@pytest.mark.parametrize("preset", ["Preset 4", "Preset 7", "Preset 8", "Preset 9"])
@pytest.mark.parametrize("ctle", [0, 400])
def test_auto_dfe_never_shrinks_the_eye(win, model, preset, ctle):
    win.preset_combo.setCurrentText(preset)
    win.channel_menu.combo.setCurrentText(model)
    win.slider_ctle["slider"].setValue(ctle)
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    before = win.eye_metrics["eye_height"]
    win.btn_auto_dfe.click()
    if model == REFLECTION:
        assert win.eye_metrics["eye_height"] > before + 0.1
    assert win.eye_metrics["eye_height"] > before - 0.002
    assert win.eye_metrics["error_count"] == 0


def test_auto_dfe_updates_controls_and_view_and_keeps_other_settings(win):
    cm1, alpha, bits = win.cm1_current, win.channel_alpha_current, win.bits.copy()
    win.btn_auto_dfe.click()
    taps = (win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current)
    for row, tap in zip((win.slider_dfe1, win.slider_dfe2, win.slider_dfe3), taps):
        assert row["edit"].text() == f"{tap:.3f}"
        assert row["slider"].value() == pytest.approx(tap * 1000, abs=1)
    assert win.rx_view_combo.currentText() == "DFE (Sample Margin)"
    assert (win.cm1_current, win.channel_alpha_current) == (cm1, alpha)
    assert np.array_equal(win.bits, bits)


def test_auto_dfe_does_not_depend_on_the_test_pattern(win):
    win.btn_auto_dfe.click()
    expected = win.dfe_tap1_current
    win.action_reset_rx.trigger()
    win.pattern_combo.setCurrentText("Alternating (0101)")
    win.btn_auto_dfe.click()
    assert win.dfe_tap1_current == expected != 0


def test_cursor_chart_follows_tx_and_rx_settings(win):
    win.channel_menu.chart_button.click()
    chart = win.channel_menu._chart
    assert list(chart.cursor_bars) == ["Channel", "CTLE", "DFE"]
    seen = [chart.cursor_summary.text()]
    for change in (
        lambda: win.preset_combo.setCurrentText("Preset 7"),
        lambda: win.slider_ctle["slider"].setValue(500),
        lambda: win.btn_auto_dfe.click(),
        lambda: win.channel_menu.combo.setCurrentText(LOSSLESS),
    ):
        change()
        assert chart.cursor_summary.text() != seen[-1]
        seen.append(chart.cursor_summary.text())


def test_pam4_cursor_chart_uses_the_current_sampling_phase(win):
    win.pam4_channel_menu.chart_button.click()
    chart = win.pam4_channel_menu._chart
    assert list(chart.cursor_bars) == ["Channel", "CTLE", "DFE"]
    win.gen6_preset_combo.setCurrentText("Q9")
    response = measure_channel_response(LOWPASS)
    taps = pam4_tx_taps(win.pam4_cm2_current, win.pam4_cm1_current, win.pam4_cp1_current)
    expected = measure_cursors(response, taps, win.pam4_t_center_phase)
    np.testing.assert_allclose(chart.cursor_bars["Channel"].opts["height"], [expected[k] for k in range(-3, 11)])
