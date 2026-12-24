"""The PAM4 sampling phase may lie after the end of the symbol, because the channel delays it."""

import sys
from dataclasses import replace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq.auto_tune import auto_pam4_dfe_taps, measure_config_channel
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.cursors import measure_cursors, pam4_tx_taps
from pcie_eq.metrics import _measure_pam4_phases, calc_pam4_eye_openings_at_phase, measure_pam4_openings
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pam4_rx import pam4_level_index, slice_pam4
from pcie_eq.pipeline import PAM4_WARMUP_SYMBOLS, run_simulation
from pcie_eq.sampling import sampling_phase_count

SPB = 32
SYMBOLS = np.random.RandomState(1).choice([-1, -1 / 3, 1 / 3, 1.0], 512)
Q5 = Pam4SimulationConfig(symbols=SYMBOLS, cm2=0.042, cm1=-0.208, cp1=0.0)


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
    window.tabs.setCurrentIndex(1)
    yield window
    window.close()


@pytest.mark.parametrize("taps", [(0, 0, 0), (0, -0.167, 0), (0.042, -0.208, 0), (0.042, -0.125, -0.05)])
@pytest.mark.parametrize("alpha", [0.02, 0.05, 0.08, 0.15])
def test_no_phase_from_minus_1_to_3_ui_is_better(taps, alpha):
    """Fewer wrong decisions come first, and then the larger eye."""
    config = replace(Q5, cm2=taps[0], cm1=taps[1], cp1=taps[2], channel_alpha=alpha)
    result = run_simulation(config)
    n = np.arange(PAM4_WARMUP_SYMBOLS, 508)
    found = {}
    for phase in range(-SPB, 3 * SPB):
        samples = result.ctle_wave[SPB * n + phase]
        eye = measure_pam4_openings(samples, SYMBOLS[n])
        wrong = np.sum(slice_pam4(samples, eye["thresholds"]) != pam4_level_index(SYMBOLS[n]))
        found[phase] = (int(wrong), eye["minimum_eye"])
    errors, height = found[result.t_center_phase]
    # The program counts a few more symbols, and its thresholds then differ slightly.
    fewest = min(wrong for wrong, _ in found.values())
    assert errors <= fewest + 2
    if fewest == 0:
        assert height >= max(eye for wrong, eye in found.values() if wrong == 0) - 0.005


@pytest.mark.parametrize("count", [512, 60, 41, 40, 30])
@pytest.mark.parametrize("noise", [0.0, 0.2])
def test_all_phases_at_once_give_the_same_as_one_by_one(count, noise):
    """With few symbols, some or all phases cannot be measured."""
    symbols = SYMBOLS[:count]
    wave = run_simulation(replace(Q5, symbols=symbols, noise_rms=noise)).ctle_wave
    heights, errors = _measure_pam4_phases(wave, symbols, SPB)
    assert heights.size == sampling_phase_count(SPB)
    sent = pam4_level_index(symbols)[20:-1]
    for phase, (height, wrong) in enumerate(zip(heights, errors)):
        found = calc_pam4_eye_openings_at_phase(wave, symbols, phase)
        assert height == (found["minimum_eye"] if found["valid"] else -np.inf)
        if found["valid"]:
            samples = wave[20 * SPB + phase::SPB][:sent.size]
            assert wrong == np.sum(slice_pam4(samples, found["thresholds"]) != sent)
    assert np.isfinite(heights).any() == (count > 41)


def test_phase_after_the_symbol_opens_the_eye():
    result = run_simulation(Q5)
    assert SPB <= result.t_center_phase < sampling_phase_count(SPB) == 48
    inside = max(calc_pam4_eye_openings_at_phase(result.ctle_wave, SYMBOLS, phase)["minimum_eye"]
                 for phase in range(SPB))
    assert result.stages["CTLE"].eye_metrics["minimum_eye"] > inside + 0.1
    assert result.symbol_errors == 0


def test_phase_without_a_delay_stays_in_the_middle():
    result = run_simulation(replace(Q5, cm2=0.0, cm1=0.0, channel=ChannelConfig(mode="none")))
    assert result.t_center_phase == SPB // 2
    assert result.measured_symbols == SYMBOLS.size - PAM4_WARMUP_SYMBOLS


@pytest.mark.parametrize("jitter", [0.0, 0.01])
def test_every_stage_uses_the_same_sample_for_each_symbol(jitter):
    """The last symbol has no sample if the phase lies after its end."""
    result = run_simulation(replace(Q5, jitter_rms=jitter, noise_rms=0.003, dfe_taps=[0.05, 0.01, 0.0]))
    phase, count = result.t_center_phase, SYMBOLS.size - 1
    assert phase >= SPB
    expected = result.ctle_wave[SPB * np.arange(count) + phase]
    np.testing.assert_array_equal(result.dfe_input_samples, expected)
    assert len(result.dfe_corrected_samples) == len(result.dfe_decisions) == count
    assert result.measured_symbols == count - PAM4_WARMUP_SYMBOLS
    used = slice(PAM4_WARMUP_SYMBOLS, count)
    wrong = ~np.isclose(result.dfe_decisions[used], SYMBOLS[used])
    assert result.stages["DFE"].symbol_errors == wrong.sum() < 10


def test_cursors_and_auto_taps_follow_the_phase():
    phase = run_simulation(Q5).t_center_phase
    cursors = measure_cursors(measure_config_channel(Q5), pam4_tx_taps(Q5.cm2, Q5.cm1, Q5.cp1), phase)
    result = run_simulation(replace(Q5, dfe_taps=auto_pam4_dfe_taps(Q5)))
    assert auto_pam4_dfe_taps(Q5) == [round(cursors[k], 3) for k in (1, 2, 3)]
    n = np.arange(50, 500)
    rebuilt = sum(value * SYMBOLS[n - k] for k, value in cursors.items() if -8 <= k <= 40)
    np.testing.assert_allclose(result.ch_wave[SPB * n + phase], rebuilt, atol=1e-3)
    assert result.stages["DFE"].eye_metrics["minimum_eye"] > result.stages["CTLE"].eye_metrics["minimum_eye"]


def test_centered_eye_and_status_use_the_phase(win):
    win.gen6_preset_combo.setCurrentText("Q5")
    phase = win.pam4_t_center_phase
    assert phase >= SPB
    assert win.pam4_status_items[(0, 3)][1].text() == f"{phase / SPB:.3f} UI"
    win.pam4_eye_mode_combo.setCurrentText("Common t_center Eye")
    wave = run_simulation(win.pam4_config()).ch_wave
    x, y = win.pam4_eye_curve.getData()
    # The middle of the first trace is the sample of the first symbol after the warm-up.
    assert x[SPB] == 1.0
    assert y[SPB] == pytest.approx(wave[SPB * PAM4_WARMUP_SYMBOLS + phase])
