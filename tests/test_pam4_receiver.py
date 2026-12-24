"""PAM4 receiver core: four-level DFE, thresholds, error counts, Auto DFE and presets by stage."""

import ast
from dataclasses import replace
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pytest

from pcie_eq import pam4_rx
from pcie_eq.auto_tune import auto_pam4_dfe_taps
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.impulse_source import ImpulseSourceConfig
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pam4_rx import (
    NOMINAL_THRESHOLDS, PAM4_LEVELS, apply_pam4_dfe, count_pam4_errors, pam4_level_index, remove_known_isi, slice_pam4
)
from pcie_eq.patterns import generate_random_pam4_symbols
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_pam4_presets

SPB = 32
LEVELS = np.array(PAM4_LEVELS)
SYMBOLS = generate_random_pam4_symbols(512, seed=11)


def _echo_channel(*echoes):
    """A lossless channel that repeats each symbol 1, 2, ... UI later with the given sizes."""
    values = [0.0] * (len(echoes) * SPB + 1)
    values[0] = 1.0
    for k, size in enumerate(echoes, start=1):
        values[k * SPB] = size
    source = ImpulseSourceConfig(source_type="user_defined", length=None, amplitude=None, values=tuple(values))
    return ChannelConfig(mode="impulse_response", impulse_source=source)


def _eyes(result):
    return {name: stage.eye_metrics["minimum_eye"] for name, stage in result.stages.items()}


def test_levels_thresholds_and_gray_code():
    assert pam4_level_index(LEVELS).tolist() == [0, 1, 2, 3]
    samples = [-2.0, -0.7, -2 / 3, -0.1, 0.0, 0.6, 2 / 3, 2.0]
    assert slice_pam4(samples, NOMINAL_THRESHOLDS).tolist() == [0, 0, 1, 1, 2, 2, 3, 3]
    # One wrong bit between neighbors and between the outer levels, two for a middle jump of two levels.
    expected = {(0, 1): 1, (1, 2): 1, (2, 3): 1, (0, 3): 1, (0, 2): 2, (1, 3): 2}
    for (decided, sent), bits in expected.items():
        assert count_pam4_errors(np.array([decided]), np.array([sent])) == (1, bits)
        assert count_pam4_errors(np.array([sent]), np.array([decided])) == (1, bits)
    assert count_pam4_errors(np.arange(4), np.arange(4)) == (0, 0)


def test_dfe_subtracts_the_decided_levels():
    taps = [0.3, -0.2, 0.1]
    sent = pam4_level_index(SYMBOLS)
    samples = SYMBOLS.copy()
    for delay, tap in enumerate(taps, start=1):
        samples[delay:] += tap * SYMBOLS[:-delay]
    corrected, decided = apply_pam4_dfe(samples, taps, NOMINAL_THRESHOLDS)
    np.testing.assert_allclose(corrected, SYMBOLS, atol=1e-12)
    np.testing.assert_array_equal(decided, sent)
    np.testing.assert_allclose(remove_known_isi(samples, taps, SYMBOLS), SYMBOLS, atol=1e-12)
    assert np.count_nonzero(slice_pam4(samples, NOMINAL_THRESHOLDS) != sent) > 100


def test_feedback_uses_the_wrong_decision_and_not_the_sent_symbol():
    # Both sent symbols are 1/3, with an echo of 0.5. Noise of 0.4 turns the first decision into 1.
    samples = [1 / 3 + 0.4, 1 / 3 + 0.5 / 3]
    corrected, decided = apply_pam4_dfe(samples, [0.5], NOMINAL_THRESHOLDS)
    assert decided.tolist() == [3, 2]
    assert corrected[1] == pytest.approx(samples[1] - 0.5 * 1.0)
    assert remove_known_isi(samples, [0.5], [1 / 3, 1 / 3])[1] == pytest.approx(1 / 3)


def test_inverted_thresholds_equal_sorted_ones():
    samples = np.linspace(-1.2, 1.2, 50)
    for thresholds in (NOMINAL_THRESHOLDS, NOMINAL_THRESHOLDS[::-1]):
        np.testing.assert_array_equal(slice_pam4(samples, thresholds), slice_pam4(samples, NOMINAL_THRESHOLDS))
        np.testing.assert_array_equal(apply_pam4_dfe(samples, [], thresholds)[1], slice_pam4(samples, NOMINAL_THRESHOLDS))


@pytest.mark.parametrize("tap, published", [(0.30, 1.050), (0.50, 1.605), (0.60, 2.401), (0.75, 3.696), (1.00, 4.000)])
def test_error_propagation_matches_published_simulation(tap, published):
    """
    IEEE 802.3ck contribution zhang_3ck_01a_0918, case 4a: symbol error ratio with a 1-tap
    DFE, divided by the ratio without error propagation, at a base ratio of 1.005e-4.

    This equals the average number of errors that follow from one error, itself included.
    Each trial forces one wrong decision and then applies normal noise.
    """
    trials, length = 6000, 48
    rng = np.random.RandomState(round(tap * 100))
    sigma = (1 / 3) / NormalDist().inv_cdf(1 - 1.005e-4 / 1.5)
    sent = rng.randint(0, 4, trials * length)
    noise = rng.normal(0, sigma, sent.size)
    # All six moves from a level to its neighbor are equally likely.
    first = np.arange(trials) * length
    move = rng.randint(0, 6, trials)
    sent[first] = np.array([0, 1, 1, 2, 2, 3])[move]
    noise[first] = np.array([1, -1, 1, -1, 1, -1])[move] * 0.36

    symbols = LEVELS[sent]
    samples = symbols + noise
    samples[1:] += tap * symbols[:-1]
    _, decided = apply_pam4_dfe(samples, [tap], NOMINAL_THRESHOLDS)
    assert np.count_nonzero(decided != sent) / trials == pytest.approx(published, rel=0.05)


def test_auto_taps_equal_the_echoes_and_open_the_eye():
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel=_echo_channel(0.2, -0.1, 0.05))
    config = replace(config, dfe_taps=auto_pam4_dfe_taps(config))
    assert config.dfe_taps == [0.2, -0.1, 0.05]
    result = run_simulation(config)
    assert _eyes(result)["Channel"] < 0.1
    assert _eyes(result)["DFE"] == pytest.approx(2 / 3)
    assert result.stages["DFE"].thresholds == pytest.approx(NOMINAL_THRESHOLDS)
    np.testing.assert_allclose(result.dfe_corrected_samples, SYMBOLS, atol=1e-12)
    np.testing.assert_allclose(result.dfe_decisions, SYMBOLS)


@pytest.mark.parametrize("alpha, ctle_gain", [(0.03, 0.0), (0.03, 0.5), (0.08, 0.0)])
def test_auto_taps_are_a_local_optimum(alpha, ctle_gain):
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=alpha, ctle_gain=ctle_gain)
    taps = auto_pam4_dfe_taps(config)
    best = _eyes(run_simulation(replace(config, dfe_taps=taps)))["DFE"]
    assert best > _eyes(run_simulation(config))["DFE"] + 0.1
    for index in range(3):
        for change in (-0.05, 0.05):
            moved = [tap + change * (k == index) for k, tap in enumerate(taps)]
            assert _eyes(run_simulation(replace(config, dfe_taps=moved)))["DFE"] < best


def test_auto_taps_ignore_noise_and_the_present_taps():
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=0.04)
    taps = auto_pam4_dfe_taps(config)
    assert auto_pam4_dfe_taps(replace(config, noise_rms=0.2, dfe_taps=[0.5, 0.5, 0.5])) == taps


def test_receiver_off_gives_equal_stages():
    result = run_simulation(Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=0.04, noise_rms=0.05, jitter_rms=0.02))
    assert result.stages["Channel"] == result.stages["CTLE"] == result.stages["DFE"]
    channel = result.stages["Channel"]
    assert (result.pam4_eye_metrics, result.thresholds, result.symbol_errors) == (
        channel.eye_metrics, channel.thresholds, channel.symbol_errors)
    assert channel.symbol_errors <= channel.bit_errors <= 2 * channel.symbol_errors
    assert channel.symbol_errors > 0
    np.testing.assert_array_equal(result.ctle_wave, result.ch_wave)


def test_ctle_opens_the_eye_but_raises_the_noise():
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=0.04)
    eyes = [_eyes(run_simulation(replace(config, ctle_gain=gain))) for gain in (0.0, 0.5)]
    assert eyes[1]["CTLE"] > eyes[0]["CTLE"] + 0.1

    quiet = run_simulation(replace(config, ctle_gain=1.0))
    noisy = run_simulation(replace(config, ctle_gain=1.0, noise_rms=0.05))
    before = np.std(noisy.ch_wave - quiet.ch_wave)
    after = np.std(noisy.ctle_wave - quiet.ctle_wave)
    assert after / before == pytest.approx(1.93, abs=0.05)


def test_dfe_does_not_raise_the_noise():
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel=_echo_channel(0.3), dfe_taps=[0.3, 0.0, 0.0])
    quiet, noisy = run_simulation(config), run_simulation(replace(config, noise_rms=0.05))
    assert noisy.stages["DFE"].symbol_errors == 0
    np.testing.assert_allclose(
        noisy.dfe_corrected_samples - quiet.dfe_corrected_samples,
        noisy.dfe_input_samples - quiet.dfe_input_samples, atol=1e-12,
    )


def test_unmeasurable_input_has_no_errors():
    for symbols in (np.array([]), np.ones(512), SYMBOLS[:30]):
        result = run_simulation(Pam4SimulationConfig(symbols=symbols, dfe_taps=[0.1, 0.0, 0.0], ctle_gain=0.5, noise_rms=0.1))
        for stage in result.stages.values():
            assert (stage.thresholds, stage.symbol_errors, stage.bit_errors) == (None, 0, 0)
        assert result.measured_symbols == 0
        assert result.dfe_decisions.size == symbols.size


def test_presets_by_stage():
    config = Pam4SimulationConfig(symbols=SYMBOLS, channel_alpha=0.04, ctle_gain=0.3, noise_rms=0.02)
    for stage in ("Channel", "CTLE", "DFE"):
        for result in compare_pam4_presets(config, stage):
            cm2, cm1, cp1 = result.tx
            single = replace(config, cm2=cm2, cm1=cm1, cp1=cp1, phase_stage=stage)
            assert (result.dfe_taps is not None) == (stage == "DFE")
            if stage == "DFE":
                assert list(result.dfe_taps) == auto_pam4_dfe_taps(single)
                single = replace(single, dfe_taps=list(result.dfe_taps))
            measured = run_simulation(single).stages[stage]
            assert (result.eye, result.errors) == (measured.eye_metrics["minimum_eye"], measured.symbol_errors)
    with pytest.raises(ValueError, match="Unknown stage"):
        compare_pam4_presets(config, "FFE")


def test_module_imports():
    tree = ast.parse(Path(pam4_rx.__file__).read_text(encoding="utf-8"))
    names = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    names |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert names == {"bisect", "numpy"}
