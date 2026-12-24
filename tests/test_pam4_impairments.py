"""PAM4 receiver noise, transmitter jitter and symbol errors."""

import sys
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.gui.constants import SPB
from pcie_eq.metrics import calc_pam4_eye_openings_at_phase, estimate_pam4_common_t_center_phase
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.patterns import generate_random_pam4_symbols
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye

SYMBOLS = generate_random_pam4_symbols(512, seed=5)
LOSSLESS = ChannelConfig(mode="none")


def _run(symbols=SYMBOLS, **settings):
    return run_simulation(Pam4SimulationConfig(symbols=symbols, **settings))


def test_lossless_thresholds_and_errors():
    result = _run(channel=LOSSLESS)
    assert result.thresholds == pytest.approx((-2 / 3, 0.0, 2 / 3))
    assert (result.symbol_errors, result.measured_symbols) == (0, 492)


def test_short_or_unmeasurable_waves_have_no_count():
    result = _run(np.ones(512), noise_rms=0.1, jitter_rms=0.05)
    assert (result.thresholds, result.measured_symbols, result.pam4_eye_metrics["minimum_eye"]) == (None, 0, 0.0)
    assert _run(np.array([]), noise_rms=0.1, jitter_rms=0.05).measured_symbols == 0


def test_error_count_matches_the_normal_distribution():
    """Thresholds are 1/3 from each level, so noise of 1/6 crosses one for more than 2 sigma."""
    result = _run(generate_random_pam4_symbols(20_000, seed=6), channel=LOSSLESS, noise_rms=1 / 6)
    # The two outer levels have one neighbour and the two inner levels have two: 1.5 on average.
    expected = result.measured_symbols * 1.5 * 0.02275
    assert abs(result.symbol_errors - expected) < 4 * np.sqrt(expected)


def test_noise_does_not_change_the_phase_or_the_thresholds():
    settings = {"channel_alpha": 0.2, "jitter_rms": 0.02}
    clean = _run(**settings)
    for seed in range(4):
        noisy = _run(noise_rms=0.05, impairment_seed=seed, channel_alpha=0.2)
        assert noisy.t_center_phase == _run(channel_alpha=0.2).t_center_phase
    noisy = _run(noise_rms=0.05, **settings)
    assert (noisy.t_center_phase, noisy.thresholds) == (clean.t_center_phase, clean.thresholds)
    np.testing.assert_array_equal(noisy.tx_wave, clean.tx_wave)
    assert (noisy.ch_wave - clean.ch_wave).std() == pytest.approx(0.05, rel=0.03)

    # The displayed eye values do include the noise.
    openings = calc_pam4_eye_openings_at_phase(noisy.ch_wave, SYMBOLS, noisy.t_center_phase)
    assert noisy.t_center_score == noisy.pam4_eye_metrics["minimum_eye"] == openings["minimum_eye"]
    assert openings["minimum_eye"] < clean.pam4_eye_metrics["minimum_eye"] - 0.05


@pytest.mark.parametrize("alpha", [0.08, 0.2])
def test_jitter_moves_the_phase_away_from_the_edge(alpha):
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=alpha)
    assert run_simulation(config).t_center_phase == 31
    result = run_simulation(replace(config, jitter_rms=0.05))
    assert 16 < result.t_center_phase < 30
    # Measured at an error rate that the short simulation cannot reach.
    weaker = replace(config, jitter_rms=0.03)
    heights = [
        smallest_opening(calculate_statistical_eye(weaker, "CTLE", phase, only_sampling_point=True), 1e-6).height
        for phase in (run_simulation(weaker).t_center_phase, *range(4, 44, 3))
    ]
    assert heights[0] >= 0.95 * max(heights) > 0.0


def test_the_random_jitter_of_the_simulation_does_not_move_the_phase():
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=0.08, jitter_rms=0.03)
    assert len({run_simulation(replace(config, impairment_seed=seed)).t_center_phase for seed in range(8)}) == 1


def test_all_eyes_have_to_be_open_as_far_as_the_edges_move():
    shape = np.full(SPB, 0.5)
    shape[10:27] = 1.0
    shape[26] = 1.01
    wave = (SYMBOLS[:, None] * shape).ravel()

    def phase(reach):
        return estimate_pam4_common_t_center_phase(wave, SYMBOLS, old_phase=3, reach=reach)[0]

    assert (phase(0), phase(5), phase(7), phase(8)) == (26, 16, 17, 18)
    # Every eye is open at every phase, but from phase 18 on at other voltages. One threshold cannot serve both.
    moved = (SYMBOLS[:, None] + np.where(np.arange(SPB) < 18, 0.0, 0.5)).ravel()
    assert estimate_pam4_common_t_center_phase(moved, SYMBOLS, reach=3)[0] == 14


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


def test_controls_change_pam4_only_and_keep_the_preset(win):
    win.gen6_preset_combo.setCurrentText("Q6")
    win.pam4_channel_menu.combo.setCurrentText("Lossless")
    nrz = win.ch_curve.getOriginalDataset()[1].copy()
    pam4 = win.pam4_ch_curve.getOriginalDataset()[1].copy()
    win.pam4_slider_noise["slider"].setValue(100)
    win.pam4_slider_jitter["slider"].setValue(40)
    assert win.gen6_preset_current == "Q6"
    assert (win.noise_rms_current, win.jitter_rms_current) == (0.0, 0.0)
    np.testing.assert_array_equal(win.ch_curve.getOriginalDataset()[1], nrz)
    assert not np.array_equal(win.pam4_ch_curve.getOriginalDataset()[1], pam4)

    label, value = win.pam4_status_items[(0, 1)]
    assert (label.text(), value.text()) == (
        "Sym / Bit Errors:", f"{win.pam4_symbol_errors} / {win.pam4_bit_errors}"
    )
    assert win.pam4_symbol_errors > 0
    assert "Out of 492 symbols and 984 Gray-coded bits" in value.toolTip()

    win.btn_pam4_reset_eq.click()
    assert win.pam4_noise_rms_current == 0.1
    win.btn_pam4_reset_channel.click()
    assert (win.pam4_noise_rms_current, win.pam4_slider_jitter["slider"].value()) == (0.0, 0)
    assert win.pam4_slider_noise["edit"].text() == "0.000"


def test_boxes(win):
    for row, target, attribute, limit in (
        (win.pam4_slider_noise, "noise", "pam4_noise_rms_current", 0.2),
        (win.pam4_slider_jitter, "jitter", "pam4_jitter_rms_current", 0.1),
    ):
        for text, value in (("0.025", 0.025), ("9", limit), ("-1", 0.0), ("x", 0.0)):
            row["edit"].setText(text)
            win.on_pam4_edit_change(target)
            assert getattr(win, attribute) == value
            assert row["edit"].text() == f"{value:.3f}"
    assert win.gen6_preset_current == "Q0"
