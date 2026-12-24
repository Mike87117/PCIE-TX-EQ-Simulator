"""Channel selection through the unified simulation pipeline."""

import numpy as np
import pytest

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.impulse_source import ImpulseSourceConfig
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.patterns import generate_random_nrz_bits, generate_random_pam4_symbols
from pcie_eq.pipeline import run_simulation

SPB = 32


def _nrz(**kwargs):
    return NrzSimulationConfig(symbols=2 * generate_random_nrz_bits(300, seed=3) - 1, dfe_taps=[0.05, 0.0, 0.0], ctle_gain=0.2, **kwargs)


def _pam4(**kwargs):
    return Pam4SimulationConfig(symbols=generate_random_pam4_symbols(300, seed=3), cm1=-0.1, **kwargs)


def _user_impulse(*values):
    source = ImpulseSourceConfig(source_type="user_defined", length=None, amplitude=None, values=values)
    return ChannelConfig(mode="impulse_response", impulse_source=source)


def _assert_same_result(actual, expected):
    for name, value in vars(expected).items():
        np.testing.assert_equal(getattr(actual, name), value, err_msg=name)


both = pytest.mark.parametrize("make", [_nrz, _pam4], ids=["nrz", "pam4"])


@both
def test_default_equals_explicit_lowpass(make):
    explicit = ChannelConfig(mode="legacy_lowpass", alpha=0.11)
    _assert_same_result(run_simulation(make(channel_alpha=0.11)), run_simulation(make(channel=explicit)))


@both
def test_selected_channel_ignores_channel_alpha(make):
    channel = ChannelConfig(mode="none")
    _assert_same_result(run_simulation(make(channel_alpha=0.01, channel=channel)), run_simulation(make(channel_alpha=0.3, channel=channel)))


@both
def test_none_and_unit_impulse_pass_the_tx_wave_through(make):
    for channel in (ChannelConfig(mode="none"), _user_impulse(1.0)):
        result = run_simulation(make(channel=channel))
        np.testing.assert_allclose(result.ch_wave, result.tx_wave, rtol=0, atol=1e-12)


@both
def test_exponential_impulse_reproduces_the_lowpass_after_warmup(make):
    """h[k] = alpha * (1 - alpha)^k is the low-pass model's own impulse response."""
    alpha = 0.08
    source = ImpulseSourceConfig(source_type="exponential_postcursor", length=600, amplitude=alpha, decay_ratio=1 - alpha)
    lowpass = run_simulation(make(channel_alpha=alpha))
    impulse = run_simulation(make(channel=ChannelConfig(mode="impulse_response", impulse_source=source)))
    warmup = 20 * SPB
    np.testing.assert_allclose(impulse.ch_wave[warmup:], lowpass.ch_wave[warmup:], rtol=0, atol=1e-12)
    name = "channel_eye_metrics" if make is _nrz else "pam4_eye_metrics"
    assert getattr(impulse, name) == pytest.approx(getattr(lowpass, name), abs=1e-12)


@both
def test_reflection_adds_a_delayed_copy(make):
    delay = 3 * SPB
    result = run_simulation(make(channel=_user_impulse(1.0, *[0.0] * (delay - 1), 0.25)))
    expected = result.tx_wave.copy()
    expected[delay:] += 0.25 * result.tx_wave[:-delay]
    np.testing.assert_allclose(result.ch_wave, expected, rtol=0, atol=1e-12)


def test_receiver_and_metrics_use_the_selected_channel():
    clean = run_simulation(_nrz(channel=_user_impulse(1.0)))
    reflected = run_simulation(_nrz(channel=_user_impulse(1.0, *[0.0] * (3 * SPB - 1), 0.25)))
    for name in ("channel_eye_metrics", "ctle_eye_metrics", "dfe_eye_metrics"):
        assert getattr(reflected, name)["eye_height"] < getattr(clean, name)["eye_height"], name


@both
def test_wrong_channel_type_is_rejected(make):
    with pytest.raises(TypeError, match="ChannelConfig"):
        run_simulation(make(channel="none"))
