"""The PCIe reference CTLE against its published curves and an independent calculation."""

from dataclasses import replace

import numpy as np
import pytest

from pcie_eq import auto_tune
from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_reference_ctle, auto_sampling_phase
from pcie_eq.auto_tune import measure_config_channel
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.cursors import measure_cursors, pam4_tx_taps
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig, Pam4SimulationResult, Pam4StageResult
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_nrz_presets, compare_pam4_presets
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle, adc_steps

SYMBOL_RATE = {"8 GT/s": 8, "16 GT/s": 16, "32 GT/s": 32, "64 GT/s": 32}
RNG = np.random.RandomState(5)
NRZ = 2.0 * RNG.randint(0, 2, 512) - 1
PAM4 = RNG.choice([-1.0, -1 / 3, 1 / 3, 1.0], 512)


def _config(rate, adc=None, **values):
    kind, symbols = (Pam4SimulationConfig, PAM4) if rate == "64 GT/s" else (NrzSimulationConfig, NRZ)
    adc = adc_steps(rate)[0] if adc is None else adc
    return kind(symbols=symbols, reference_ctle=ReferenceCtle(rate, adc), **values)


def _db(rate, adc, ghz):
    return 20 * np.log10(np.abs(ReferenceCtle(rate, adc).response(np.asarray(ghz) / SYMBOL_RATE[rate])))


def _published(rate, adc, ghz):
    """The equations of docs/REFERENCE_CTLE.md written out one by one, instead of the shared form of the program."""
    s, a = 1j * np.asarray(ghz), 10 ** (adc / 20)
    if rate in ("8 GT/s", "16 GT/s"):
        p1, p2 = 2, SYMBOL_RATE[rate]
        return p2 * (s + a * p1) / ((s + p1) * (s + p2))
    if rate == "32 GT/s":
        z1, p2, p3 = 0.45, 9.5, 28
        p1 = 1.65 * z1
        return p1 * p3 ** 2 / z1 * (s + z1) * (s + a * p2) / ((s + p1) * (s + p2) * (s + p3) ** 2)
    z1, p2, p3, p4, p5 = 0.25, 7.7, 22, 28, 32
    p1 = 1.3 * z1
    z3 = 7.7
    return p1 * p3 * p4 * p5 ** 2 / (z1 * z3) * (s + z1) * (s + a * p2) * (s + z3) / (
        (s + p1) * (s + p2) * (s + p3) * (s + p4) * (s + p5) ** 2)


@pytest.mark.parametrize("rate, steps", [
    ("8 GT/s", range(-6, -13, -1)), ("16 GT/s", range(-6, -13, -1)),
    ("32 GT/s", range(-5, -16, -1)), ("64 GT/s", range(-5, -16, -1)),
])
def test_response_follows_the_published_equations(rate, steps):
    assert list(adc_steps(rate)) == list(steps)
    ghz = np.geomspace(0.001, 200, 500)
    for adc in steps:
        response = ReferenceCtle(rate, adc).response(ghz / SYMBOL_RATE[rate])
        np.testing.assert_allclose(response, _published(rate, adc, ghz), rtol=1e-12)
        assert _db(rate, adc, 0.0) == pytest.approx(adc, abs=1e-9)


@pytest.mark.parametrize("rate, adc, ghz, gain", [
    # Read from the plots in the Siemens paper (figures 33 and 34).
    ("8 GT/s", -6, 100, -22), ("16 GT/s", -6, 100, -16),
    # The peak of about 4 dB that Teledyne LeCroy states for 64 GT/s.
    ("64 GT/s", -5, 15.3, 4),
])
def test_response_agrees_with_published_plots(rate, adc, ghz, gain):
    assert _db(rate, adc, ghz) == pytest.approx(gain, abs=0.3)


@pytest.mark.parametrize("rate", REFERENCE_CTLE_RATES)
def test_waveform_matches_its_fourier_series(rate):
    """A repeating sequence of steps has an exact series, which needs neither poles nor residues of the program."""
    count, spb, adc = 16, 32, adc_steps(rate)[-1]
    symbols = RNG.choice([-1.0, -1 / 3, 1 / 3, 1.0], count)
    k = np.arange(-40000, 40001)
    series = np.fft.fft(symbols)[k % count] / count * np.exp(-1j * np.pi * k / count) * np.sinc(k / count)
    series = series * _published(rate, adc, k / count * SYMBOL_RATE[rate])
    samples = np.arange(0, count * spb, 7)
    # Each sample is the value at the end of its sample period.
    expected = [np.sum(series * np.exp(2j * np.pi * k * (n + 1) / spb / count)).real for n in samples]
    repeats = 24
    wave = ReferenceCtle(rate, adc).apply(np.tile(np.repeat(symbols, spb), repeats), spb)
    np.testing.assert_allclose(wave[-count * spb:][samples], expected, atol=2e-3)


@pytest.mark.parametrize("rate", REFERENCE_CTLE_RATES)
def test_filter_is_causal_linear_and_starts_settled(rate):
    ctle = ReferenceCtle(rate, -9)
    wave = RNG.standard_normal(3000)
    changed = wave.copy()
    changed[1700:] = 5.0
    np.testing.assert_allclose(ctle.apply(wave)[:1700], ctle.apply(changed)[:1700], atol=1e-12)
    assert np.abs(ctle.apply(wave)[1700] - ctle.apply(changed)[1700]) > 0.01
    np.testing.assert_allclose(ctle.apply(2 * wave + changed), 2 * ctle.apply(wave) + ctle.apply(changed), atol=1e-12)
    np.testing.assert_allclose(ctle.apply(np.full(500, 0.8)), 0.8 * 10 ** (-9 / 20), rtol=1e-9)
    assert ctle.apply(np.array([])).size == 0


def test_more_samples_per_ui_give_the_same_waveform():
    ctle = ReferenceCtle("32 GT/s", -12)
    coarse, fine = (ctle.apply(np.repeat(NRZ, spb), spb) for spb in (32, 128))
    np.testing.assert_allclose(coarse, fine[3::4], atol=1e-9)


@pytest.mark.parametrize("rate", ["2.5 GT/s", "5 GT/s", "128 GT/s", ""])
def test_rates_without_published_values_are_rejected(rate):
    with pytest.raises(ValueError, match="no reference CTLE"):
        ReferenceCtle(rate, -6)


@pytest.mark.parametrize("rate, adc", [
    ("8 GT/s", -5), ("16 GT/s", -13), ("32 GT/s", -4), ("64 GT/s", -16), ("32 GT/s", -7.5), ("32 GT/s", float("nan")),
])
def test_adc_outside_the_published_steps_is_rejected(rate, adc):
    with pytest.raises(ValueError, match="Adc"):
        ReferenceCtle(rate, adc)


@pytest.mark.parametrize("rate", REFERENCE_CTLE_RATES)
def test_pipeline_uses_the_reference_instead_of_the_boost(rate):
    config = _config(rate, noise_rms=0.01)
    result = run_simulation(config)
    np.testing.assert_array_equal(result.ctle_wave, config.reference_ctle.apply(result.ch_wave))
    ignored = run_simulation(replace(config, ctle_gain=0.7, ctle_alpha=0.2))
    np.testing.assert_array_equal(ignored.ctle_wave, result.ctle_wave)
    np.testing.assert_array_equal(ignored.dfe_corrected_samples, result.dfe_corrected_samples)


def test_cursors_predict_the_samples_after_the_reference_ctle():
    config = replace(_config("64 GT/s", -13), channel_alpha=0.05, cm2=0.04, cm1=-0.15, cp1=-0.05)
    result = run_simulation(config)
    cursors = measure_cursors(
        measure_config_channel(config), pam4_tx_taps(config.cm2, config.cm1, config.cp1), result.t_center_phase,
        reference_ctle=config.reference_ctle,
    )
    n = np.arange(300, 480)  # The long tail of this CTLE needs earlier symbols.
    predicted = sum(value * PAM4[n - k] for k, value in cursors.items() if -30 <= k <= 200)
    np.testing.assert_allclose(result.dfe_input_samples[n], predicted, atol=1e-4)


def test_auto_dfe_uses_the_reference_ctle():
    for config, auto in ((_config("32 GT/s", -12), auto_dfe_taps), (_config("64 GT/s", -12), auto_pam4_dfe_taps)):
        config = replace(config, channel_alpha=0.04)
        assert auto(config) != auto(replace(config, reference_ctle=None))


def _eye(config, stage):
    result = run_simulation(config)
    if isinstance(config, Pam4SimulationConfig):
        return result.stages[stage].eye_metrics["minimum_eye"]
    return (result.dfe_eye_metrics if stage == "DFE" else result.ctle_eye_metrics)["eye_height"]


@pytest.mark.parametrize("stage", ["CTLE", "DFE"])
@pytest.mark.parametrize("rate, alpha", [("16 GT/s", 0.01), ("32 GT/s", 0.015), ("64 GT/s", 0.03)])
def test_auto_adc_is_the_best_of_all_steps(rate, alpha, stage):
    config = _config(rate, channel_alpha=alpha, noise_rms=0.004)
    tuned = auto_reference_ctle(config, stage)
    eyes = {}
    for adc in adc_steps(rate):
        other = replace(config, reference_ctle=ReferenceCtle(rate, adc))
        if rate != "64 GT/s":
            other = replace(other, sampling_phase=auto_sampling_phase(other, stage))
        else:
            other = replace(other, phase_stage=stage)
        if stage == "DFE":
            other = replace(other, dfe_taps=(auto_pam4_dfe_taps if rate == "64 GT/s" else auto_dfe_taps)(other))
        eyes[adc] = _eye(other, stage)
    assert _eye(tuned, stage) == max(eyes.values()) == eyes[tuned.reference_ctle.adc_db]
    # What was not tuned stays.
    assert (tuned.channel_alpha, tuned.noise_rms, tuned.reference_ctle.data_rate) == (alpha, 0.004, rate)
    if stage == "CTLE":
        assert tuned.dfe_taps == config.dfe_taps


def test_more_loss_needs_a_lower_adc():
    chosen = [
        auto_reference_ctle(_config("32 GT/s", channel_alpha=alpha), "CTLE").reference_ctle.adc_db
        for alpha in (0.08, 0.02, 0.008)
    ]
    assert chosen[0] == -5 and chosen == sorted(chosen, reverse=True) and chosen[2] < -8


def test_auto_adc_prefers_a_closed_eye_over_one_that_cannot_be_measured(monkeypatch):
    """An eye that cannot be measured is reported as 0, which is more than the value of a closed eye."""
    def simulate(config):
        adc = config.reference_ctle.adc_db
        stage = Pam4StageResult({"minimum_eye": 0.0}) if adc > -8 else Pam4StageResult({"minimum_eye": adc / 100}, (0, 0, 0))
        return Pam4SimulationResult(stages={"CTLE": stage})

    monkeypatch.setattr(auto_tune, "run_simulation", simulate)
    assert auto_reference_ctle(_config("64 GT/s"), "CTLE").reference_ctle.adc_db == -8


def test_preset_comparison_uses_the_reference_ctle():
    for config, compare in ((_config("32 GT/s", -9), compare_nrz_presets), (_config("64 GT/s", -9), compare_pam4_presets)):
        config = replace(config, channel=ChannelConfig(mode="legacy_lowpass", alpha=0.03))
        eyes, simple = ([r.eye for r in compare(c, "CTLE")] for c in (config, replace(config, reference_ctle=None)))
        assert eyes != simple
