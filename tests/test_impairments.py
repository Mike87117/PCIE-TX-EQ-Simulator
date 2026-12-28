"""Receiver noise and transmitter jitter."""

import ast
import sys
from pathlib import Path

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from main import PCIeTxEqSimulator
from pcie_eq import impairments
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.gui.constants import SPB
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI, MAX_JITTER_RMS_UI, add_receiver_noise, jittered_wave
from pcie_eq.metrics import resolve_nrz_sampling_phase
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import smallest_opening
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.statistical_eye import calculate_statistical_eye

SYMBOLS = 2 * generate_random_nrz_bits(512, seed=5) - 1
LOSSLESS = ChannelConfig(mode="none")


def test_noise_has_the_requested_normal_distribution():
    noise = add_receiver_noise(np.zeros(200_000), 0.05)
    assert abs(noise.mean()) < 0.05 * 0.01
    assert noise.std() == pytest.approx(0.05, rel=0.01)
    for sigmas, share in ((1, 0.6827), (2, 0.9545), (3, 0.9973)):
        assert np.mean(np.abs(noise) < 0.05 * sigmas) == pytest.approx(share, abs=0.005)
    neighbours = np.corrcoef(noise[:-1], noise[1:])[0, 1]
    assert abs(neighbours) < 0.01


def _edge_times(wave):
    """Measure each edge of an alternating +1/-1 wave from the area below it, in UI from its ideal place."""
    bits = np.arange(1, len(wave) // SPB)
    windows = wave[bits[:, None] * SPB + np.arange(-SPB // 2, SPB // 2)]
    return windows.sum(axis=1) / (2 * SPB) * np.where(bits % 2 == 1, 1.0, -1.0)


def test_jitter_moves_edges_by_the_requested_amount():
    levels = np.tile([1.0, -1.0], 20_000)
    shift = _edge_times(jittered_wave(levels, SPB, 0.05))
    assert abs(shift.mean()) < 0.05 * 0.03
    # Limiting a normal distribution at three sigma lowers its spread by 0.25%.
    assert shift.std() == pytest.approx(0.05, rel=0.02)
    assert np.abs(shift).max() == pytest.approx(0.15)
    # The smallest slider step moves edges by less than one sample. It must still be exact.
    np.testing.assert_allclose(_edge_times(jittered_wave(levels, SPB, 0.001)), shift / 50, atol=1e-12)


def test_deterministic_jitter_moves_every_edge_by_half_of_it():
    levels = np.tile([1.0, -1.0], 20_000)
    shift = _edge_times(jittered_wave(levels, SPB, 0.0, dj=0.1))
    np.testing.assert_allclose(np.abs(shift), 0.05, atol=1e-12)
    # Both sides are equally likely, and do not depend on the edge before.
    assert abs(shift.mean()) < 0.05 * 0.03
    assert abs(np.corrcoef(shift[:-1], shift[1:])[0, 1]) < 0.03


def test_duty_cycle_distortion_makes_long_and_short_symbols():
    levels = np.tile([1.0, -1.0], 50)
    shift = _edge_times(jittered_wave(levels, SPB, 0.0, dcd=0.08))
    np.testing.assert_allclose(shift[1::2], 0.04, atol=1e-12)  # Before the even symbols.
    np.testing.assert_allclose(shift[::2], -0.04, atol=1e-12)
    # A late edge and then an early one: every second symbol is shorter by the whole value.
    np.testing.assert_allclose(1 + np.diff(shift)[1::2], 0.92, atol=1e-12)


def test_types_of_jitter_add_up():
    levels = np.tile([1.0, -1.0], 500)
    together = _edge_times(jittered_wave(levels, SPB, 0.02, dj=0.1, dcd=0.06))
    alone = [_edge_times(jittered_wave(levels, SPB, *types)) for types in ((0.02,), (0.0, 0, 0.1), (0.0, 0, 0.0, 0.06))]
    np.testing.assert_allclose(together, np.sum(alone, axis=0), atol=1e-12)


def test_largest_jitter_of_all_types_never_passes_the_middle_of_a_bit():
    levels = np.array([0.5, 1.0, -0.7, -0.5, 0.9] * 2000)
    wave = jittered_wave(levels, SPB, MAX_JITTER_RMS_UI, dj=MAX_DJ_UI, dcd=MAX_DCD_UI).reshape(-1, SPB)
    before, after = np.concatenate([levels[:1], levels[:-1]]), np.concatenate([levels[1:], levels[-1:]])
    # The first half can only have this level and the one before it, and the second half this one and the next.
    for half, other in ((wave[:, :SPB // 2], before), (wave[:, SPB // 2:], after)):
        low, high = np.minimum(levels, other)[:, None], np.maximum(levels, other)[:, None]
        assert np.all(half >= low - 1e-12) and np.all(half <= high + 1e-12)
    assert np.any(np.abs(wave[:, SPB // 2 - 2] - levels) > 0.1)  # It comes close.


def test_largest_jitter_keeps_levels_and_never_reaches_the_middle_of_a_bit():
    levels = np.array([0.5, 1.0, -0.7, -0.5, 0.9] * 200)
    wave = jittered_wave(levels, SPB, MAX_JITTER_RMS_UI).reshape(-1, SPB)
    np.testing.assert_allclose(wave[:, 10:22], np.repeat(levels[:, None], 12, axis=1), atol=1e-12)
    assert wave.min() >= -0.7 - 1e-12 and wave.max() <= 1.0 + 1e-12


def test_zero_leaves_the_waves_untouched():
    wave = np.arange(5.0)
    assert add_receiver_noise(wave, 0.0) is wave
    np.testing.assert_array_equal(jittered_wave(SYMBOLS, SPB, 0.0), np.repeat(SYMBOLS, SPB))
    assert jittered_wave(np.array([]), SPB, 0.05).size == 0
    assert jittered_wave(np.array([1.0]), SPB, 0.05).tolist() == [1.0] * SPB


def test_values_depend_only_on_the_seed():
    state = np.random.get_state()[1].copy()
    first = add_receiver_noise(np.zeros(100), 0.1, seed=1)
    np.testing.assert_array_equal(first, add_receiver_noise(np.zeros(100), 0.1, seed=1))
    np.testing.assert_allclose(first / 2, add_receiver_noise(np.zeros(100), 0.05, seed=1))
    assert not np.array_equal(first, add_receiver_noise(np.zeros(100), 0.1, seed=2))
    np.testing.assert_array_equal(state, np.random.get_state()[1])


@pytest.mark.parametrize("value", [-0.01, float("nan"), float("inf")])
def test_bad_values_are_rejected(value):
    with pytest.raises(ValueError, match="noise_rms"):
        add_receiver_noise(np.zeros(4), value)
    with pytest.raises(ValueError, match="jitter_rms"):
        jittered_wave(SYMBOLS, SPB, value)
    with pytest.raises(ValueError, match="jitter_rms"):
        jittered_wave(SYMBOLS, SPB, MAX_JITTER_RMS_UI + 0.001)
    for name, limit in (("dj", MAX_DJ_UI), ("dcd", MAX_DCD_UI)):
        for wrong in (value, limit + 0.001):
            with pytest.raises(ValueError, match=name):
                jittered_wave(SYMBOLS, SPB, 0.0, **{name: wrong})


def test_noise_enters_after_the_channel_and_before_the_ctle():
    clean = run_simulation(NrzSimulationConfig(symbols=SYMBOLS, ctle_gain=0.5))
    noisy = run_simulation(NrzSimulationConfig(symbols=SYMBOLS, ctle_gain=0.5, noise_rms=0.05))
    np.testing.assert_array_equal(clean.tx_wave, noisy.tx_wave)
    noise = noisy.ch_wave - clean.ch_wave
    assert noise.std() == pytest.approx(0.05, rel=0.03)
    np.testing.assert_allclose(noisy.ctle_wave - clean.ctle_wave, apply_ctle(noise, 0.5), atol=1e-12)
    assert (noisy.ctle_wave - clean.ctle_wave).std() > 1.3 * noise.std()


def test_error_count_matches_the_normal_distribution():
    """A lossless eye of height 1 on each side of zero, with noise 0.5, has an error for 2 sigma."""
    symbols = 2 * generate_random_nrz_bits(20_000, seed=6) - 1
    config = NrzSimulationConfig(symbols=symbols, pre_db=0.0, de_db=0.0, channel=LOSSLESS, noise_rms=0.5)
    errors = run_simulation(config).dfe_eye_metrics["error_count"]
    expected = 19_980 * 0.02275
    assert abs(errors - expected) < 4 * np.sqrt(expected)


def test_strong_noise_makes_the_largest_ctle_boost_worse():
    symbols = 2 * generate_random_nrz_bits(8000, seed=3) - 1

    def errors(gain):
        config = NrzSimulationConfig(symbols=symbols, pre_db=0.0, de_db=0.0, noise_rms=0.2, ctle_gain=gain)
        return run_simulation(config).dfe_eye_metrics["error_count"]

    assert errors(0.4) < errors(0.0)
    assert errors(0.4) < errors(1.0)


def test_the_eye_has_to_be_open_as_far_as_the_edges_move():
    shape = np.full(SPB, 0.5)
    shape[10:27] = 1.0
    shape[26] = 1.001
    wave = (SYMBOLS[:, None] * shape).ravel()
    assert resolve_nrz_sampling_phase(wave, SYMBOLS) == 26
    # The phase nearest the middle whose whole range is in the high part, 10 to 26.
    assert resolve_nrz_sampling_phase(wave, SYMBOLS, reach=5) == 16
    assert resolve_nrz_sampling_phase(wave, SYMBOLS, reach=7) == 17
    assert resolve_nrz_sampling_phase(wave, SYMBOLS, reach=8) == 18
    # A larger eye that is too narrow does not count.
    shape[2:6] = 3.0
    assert resolve_nrz_sampling_phase((SYMBOLS[:, None] * shape).ravel(), SYMBOLS, reach=7) == 17


def test_core_has_no_gui_imports():
    tree = ast.parse(Path(impairments.__file__).read_text(encoding="utf-8"))
    modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    modules |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert modules == {"numpy"}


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


def test_controls_start_at_zero_and_change_the_plots(win):
    assert (win.slider_noise["edit"].text(), win.slider_jitter["edit"].text()) == ("0.000", "0.000")
    tx, ch = win.tx_curve.getOriginalDataset()[1].copy(), win.ch_curve.getOriginalDataset()[1].copy()
    win.slider_noise["slider"].setValue(50)
    np.testing.assert_array_equal(win.tx_curve.getOriginalDataset()[1], tx)
    assert not np.array_equal(win.ch_curve.getOriginalDataset()[1], ch)
    win.slider_noise["slider"].setValue(0)
    np.testing.assert_array_equal(win.ch_curve.getOriginalDataset()[1], ch)
    win.slider_jitter["slider"].setValue(50)
    assert not np.array_equal(win.tx_curve.getOriginalDataset()[1], tx)


def test_boxes(win):
    for row, target, attribute, limit in (
        (win.slider_noise, "noise", "noise_rms_current", 0.2), (win.slider_jitter, "jitter", "jitter_rms_current", 0.1),
    ):
        for text, value in (("0.025", 0.025), ("9", limit), ("-1", 0.0), ("x", 0.0)):
            row["edit"].setText(text)
            win.on_edit_change(target)
            assert getattr(win, attribute) == value
            assert row["edit"].text() == f"{value:.3f}"
    assert win.control_mode == "db"


@pytest.mark.parametrize("action, cleared", [("action_reset_channel", True), ("action_reset_all", True), ("action_reset_rx", False)])
def test_resets(win, action, cleared):
    win.slider_noise["slider"].setValue(50)
    win.slider_jitter["slider"].setValue(50)
    getattr(win, action).trigger()
    assert (win.noise_rms_current == 0.0) == cleared
    assert (win.slider_jitter["slider"].value() == 0) == cleared


def test_auto_buttons_ignore_noise(win):
    results = []
    for noise in (0, 100):
        win.on_reset_all()
        win.slider_noise["slider"].setValue(noise)
        win.btn_auto_phase.click()
        win.btn_auto_dfe.click()
        results.append((win.sampling_phase_current, win.dfe_tap1_current, win.dfe_tap2_current, win.dfe_tap3_current))
        assert win.noise_rms_current == noise / 1000
    assert results[0] == results[1]


@pytest.mark.parametrize("preset", ["Preset 4", "Preset 7", "Preset 8"])
@pytest.mark.parametrize("alpha", [80, 200])
def test_auto_phase_moves_away_from_the_edge_with_jitter(win, preset, alpha):
    win.preset_combo.setCurrentText(preset)
    win.slider_alpha["slider"].setValue(alpha)
    win.slider_jitter["slider"].setValue(50)
    win.btn_auto_phase.click()
    assert 8 <= win.sampling_phase_current <= 29

    # Measured at an error rate that the short simulation cannot reach.
    config = win.nrz_config()
    heights = [
        smallest_opening(calculate_statistical_eye(config, "CTLE", phase, only_sampling_point=True), 1e-12).height
        for phase in (win.sampling_phase_current, *range(4, SPB, 3))
    ]
    assert heights[0] >= 0.95 * max(heights)
