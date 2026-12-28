"""The NRZ eye height groups samples by the sent bit, not by the sign of the sample."""

import sys

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.gui.channel_menu import build_reflection_channel
from pcie_eq.metrics import calculate_eye_metrics, calculate_nrz_eye_metrics
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_nrz_presets
from pcie_eq.tx_eq import resolve_nrz_preset

SPB = 32
SYMBOLS = 2 * generate_random_nrz_bits(512, seed=1) - 1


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


def _height(samples, **kwargs):
    return calculate_nrz_eye_metrics(np.repeat(samples, SPB), sampling_phase=16, **kwargs)["eye_height"]


def test_inverted_signal_is_a_closed_eye():
    """Every bit is wrong here, but the signs alone look like a perfect eye."""
    assert _height(-SYMBOLS.astype(float)) == 2.0
    assert _height(-SYMBOLS.astype(float), symbols=SYMBOLS) == -2.0
    assert _height(SYMBOLS.astype(float), symbols=SYMBOLS) == 2.0


def test_many_wrong_bits_close_the_eye_and_few_do_not():
    for share, expected in ((0.02, 2.0), (0.2, -2.0)):
        wrong = np.random.RandomState(0).uniform(size=SYMBOLS.size) < share
        samples = np.where(wrong, -SYMBOLS, SYMBOLS).astype(float)
        assert _height(samples, symbols=SYMBOLS) == expected


def test_heights_are_the_percentiles_of_both_sent_groups():
    samples = 0.2 * SYMBOLS + np.random.RandomState(0).normal(0, 0.3, SYMBOLS.size)
    metrics = calculate_nrz_eye_metrics(
        np.repeat(samples, SPB), sampling_phase=16, symbols=SYMBOLS
    )
    shown = slice(20, 512)
    ones, zeros = (samples[shown][SYMBOLS[shown] == bit] for bit in (1, -1))
    assert metrics["eye_height"] == pytest.approx(np.percentile(ones, 5) - np.percentile(zeros, 95))
    assert metrics["margin_5pct"] == metrics["eye_height"] / 2
    assert metrics["eye_height"] < 0


@pytest.mark.parametrize("sent", [1, -1])
def test_one_sent_level_has_no_eye(sent):
    samples = np.tile([0.5, -0.5], 256)
    assert _height(samples, symbols=np.full(512, sent)) == 0.0


@pytest.mark.parametrize("phase", [0, 5, 31])
def test_each_sample_belongs_to_its_own_bit(phase):
    wave = np.repeat(SYMBOLS.astype(float), SPB)
    metrics = calculate_eye_metrics(wave, reference_symbols=SYMBOLS, spb=SPB, sampling_phase=phase)
    assert metrics["eye_height"] == 2.0


def test_each_sample_belongs_to_its_own_bit_at_a_late_phase():
    """After a delay of half a bit, phase 40 still samples the same bit and not the next one."""
    wave = np.roll(np.repeat(SYMBOLS.astype(float), SPB), 16)
    assert calculate_nrz_eye_metrics(wave, sampling_phase=40, symbols=SYMBOLS)["eye_height"] == 2.0


@pytest.mark.parametrize("phase", [0, 16, 30, 40])
def test_every_stage_has_the_same_height_for_the_same_samples(phase):
    """Without CTLE and DFE, all three stages see the same samples."""
    for seed in range(5):
        symbols = 2 * generate_random_nrz_bits(512, seed=seed) - 1
        result = run_simulation(NrzSimulationConfig(
            symbols=symbols, channel_alpha=0.05, noise_rms=0.03, sampling_phase=phase, impairment_seed=seed
        ))
        samples, sent = result.ch_wave[phase::SPB][20:], symbols[20:]
        sent = sent[:samples.size]
        height = np.percentile(samples[sent == 1], 5) - np.percentile(samples[sent == -1], 95)
        for metrics in (result.channel_eye_metrics, result.ctle_eye_metrics, result.dfe_eye_metrics):
            assert metrics["eye_height"] == pytest.approx(height, abs=1e-12)
            assert metrics["center_spread"] == pytest.approx(np.ptp(samples), abs=1e-12)
        assert len(result.dfe_input_samples) == samples.size + 20


def test_a_single_pulse_counts_in_every_view(win):
    """The DFE view used to leave out the only sent one, as a part of the worst 5%."""
    win.pattern_combo.setCurrentText("Single Bit Pulse")
    win.slider_alpha["slider"].setValue(30)
    shown = set()
    for view in range(3):
        win.rx_view_combo.setCurrentIndex(view)
        shown.add(tuple(win.status_items[name][1].text() for name in ("Simulated Eye", "Center Spread")))
    assert len(shown) == 1
    assert win.eye_metrics["eye_height"] < 1.5


def test_height_does_not_change_when_a_slider_is_released(win, monkeypatch):
    """While dragging, fewer traces are drawn, but all bits are measured."""
    win.slider_noise["slider"].setValue(30)
    released = win.eye_metrics["eye_height"]
    win.eye_metrics = {}
    monkeypatch.setattr(win, "should_update_realtime_eye", lambda: True)
    win.update_nrz_realtime()
    assert win.eye_metrics["eye_height"] == released


@pytest.mark.parametrize("ctle", [0.0, 0.4])
def test_main_window_and_preset_table_agree_with_many_errors(ctle):
    config = NrzSimulationConfig(
        symbols=SYMBOLS, channel=build_reflection_channel(0.01, -0.5, 96), ctle_gain=ctle, noise_rms=0.05
    )
    for stage, field in (("Channel", "channel_eye_metrics"), ("CTLE", "ctle_eye_metrics")):
        results = compare_nrz_presets(config, stage)
        assert max(result.errors for result in results) > 50
        for result in results:
            _, _, pre_db, de_db = resolve_nrz_preset(result.preset)
            run = run_simulation(NrzSimulationConfig(
                symbols=SYMBOLS, channel=config.channel, ctle_gain=ctle, noise_rms=0.05,
                pre_db=pre_db, de_db=de_db, sampling_phase=result.phase,
            ))
            assert getattr(run, field)["eye_height"] == result.eye
            if result.errors > 50:
                assert result.eye < 0


def test_window_shows_a_closed_eye_as_negative(win):
    win.slider_alpha["slider"].setValue(10)
    value = win.status_items["Simulated Eye"][1]
    for view in ("Channel (Before RX EQ)", "DFE (Sample Margin)"):
        win.rx_view_combo.setCurrentText(view)
        assert float(value.text()) < 0 and "Simulated Eye -" in win.eye_plot.plotItem.titleLabel.text
    assert "0 or less" in value.parentWidget().toolTip()


def test_results_show_the_same_quantity_in_every_view(win):
    """The DFE view used to show half the eye height, which made the DFE look worse than it is."""
    win.slider_alpha["slider"].setValue(30)
    win.btn_auto_dfe.click()
    for view in range(3):
        win.rx_view_combo.setCurrentIndex(view)
        assert f"Simulated Eye {win.eye_metrics['eye_height']:.4f}" in win.eye_plot.plotItem.titleLabel.text
    # The last view is that of the last stage in use, to which the panel of the link belongs.
    assert win.status_items["Simulated Eye"][1].text() == f"{win.eye_metrics['eye_height']:.4f}"
