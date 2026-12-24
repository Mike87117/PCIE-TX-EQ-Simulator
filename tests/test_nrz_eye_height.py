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
        assert _height(samples, symbols=SYMBOLS, max_traces=512) == expected


def test_heights_are_the_percentiles_of_both_sent_groups():
    samples = 0.2 * SYMBOLS + np.random.RandomState(0).normal(0, 0.3, SYMBOLS.size)
    metrics = calculate_nrz_eye_metrics(
        np.repeat(samples, SPB), sampling_phase=16, max_traces=512, symbols=SYMBOLS
    )
    # The first trace is centered on symbol 20, and the last one still needs a full UI on both sides.
    shown = slice(20, 511)
    ones, zeros = (samples[shown][SYMBOLS[shown] == bit] for bit in (1, -1))
    assert metrics["eye_height"] == pytest.approx(np.percentile(ones, 5) - np.percentile(zeros, 95))
    assert metrics["margin_5pct"] == metrics["eye_height"] / 2
    assert metrics["eye_height"] < 0


@pytest.mark.parametrize("sent", [1, -1])
def test_one_sent_level_has_no_eye(sent):
    samples = np.tile([0.5, -0.5], 256)
    assert _height(samples, symbols=np.full(512, sent)) == 0.0


@pytest.mark.parametrize("phase", [0, 5, 31])
def test_each_trace_uses_the_bit_at_its_center(phase):
    wave = np.repeat(SYMBOLS.astype(float), SPB)
    for max_traces in (60, 200):
        metrics = calculate_eye_metrics(
            wave, reference_symbols=SYMBOLS, max_traces=max_traces, spb=SPB, sampling_phase=phase
        )
        assert metrics["eye_height"] == 2.0


def test_each_trace_uses_its_own_bit_at_a_late_phase():
    """After a delay of half a bit, phase 40 still samples the same bit and not the next one."""
    wave = np.roll(np.repeat(SYMBOLS.astype(float), SPB), 16)
    for max_traces in (60, 200):
        metrics = calculate_nrz_eye_metrics(wave, max_traces=max_traces, sampling_phase=40, symbols=SYMBOLS)
        assert metrics["eye_height"] == 2.0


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
    label, value = win.status_items[(1, 3)]
    assert label.text() == "Eye:"
    assert float(value.text().split(" / ")[0]) < 0
    assert "0 or less" in value.toolTip()
    win.rx_view_combo.setCurrentText("DFE (Sample Margin)")
    assert label.text() == "Eye:"
    assert "0 or less" in value.toolTip()


def test_status_panel_shows_the_same_quantity_in_every_view(win):
    """The DFE view used to show half the eye height, which made the DFE look worse than it is."""
    win.slider_alpha["slider"].setValue(30)
    win.btn_auto_dfe.click()
    for view in range(3):
        win.rx_view_combo.setCurrentIndex(view)
        label, value = win.status_items[(1, 3)]
        assert label.text() == "Eye:"
        assert value.text().split(" / ")[0] == f"{win.eye_metrics['eye_height']:.4f}"
