"""Impulse response of the lossy line, checked with separate calculations."""

from math import erfc

import numpy as np
import pytest

from pcie_eq import lossy_line
from pcie_eq.lossy_line import LOSS_LIMITS_DB, build_lossy_line, line_gain, loss_at_ratio
from pcie_eq.touchstone import check_s21, s21_to_impulse

SPB = 32


def _response(loss_db, ratio=1.0):
    source = build_lossy_line(loss_db, SPB, ratio).impulse_source
    return np.array(source.values), source.impulse_zero_index


@pytest.mark.parametrize("loss_db", [3.0, 15.0, 28.0, 40.0])
def test_loss_follows_the_formula(loss_db):
    values, _ = _response(loss_db)
    frequency = np.array([0.02, 0.1, 0.5, 1.0])
    turns = np.exp(-1j * np.pi * np.outer(frequency, np.arange(values.size)) / SPB)
    loss = -20 * np.log10(np.abs(turns @ values))
    # Half of the loss grows with the square root of the frequency, and half with the frequency.
    np.testing.assert_allclose(loss, loss_db * (np.sqrt(frequency) + frequency) / 2, atol=0.06)
    # A line does not weaken a constant level. The part of the response after 256 UI is missing.
    assert 0.92 < values.sum() < 1.0


@pytest.mark.parametrize("loss_db, ratio, expected", [
    (3.0, 5 / 64, 0.54), (15.0, 0.5, 9.05), (15.0, 2.0, 25.61), (40.0, 5 / 64, 7.15), (28.0, 2.0, 47.80),
])
def test_same_line_at_another_rate(loss_db, ratio, expected):
    """At the same frequency in GHz, the line has the same loss at every rate."""
    assert loss_at_ratio(loss_db, ratio) == pytest.approx(expected, abs=0.01)
    values, zero = _response(loss_db, ratio)
    used = np.array([0.05, 0.25, 1.0])  # Multiples of the Nyquist frequency of the rate in use.
    turns = np.exp(-1j * np.pi * np.outer(used, np.arange(values.size)) / SPB)
    at_set_rate = used * ratio
    np.testing.assert_allclose(
        -20 * np.log10(np.abs(turns @ values)), loss_db * (np.sqrt(at_set_rate) + at_set_rate) / 2, atol=0.1
    )
    assert values.argmax() == zero and values.min() > -1e-3 * values.max()


def test_extreme_rates_stay_within_the_limits():
    for loss_db in LOSS_LIMITS_DB:
        for ratio in (5 / 64, 12.8):
            values, zero = _response(loss_db, ratio)
            assert np.all(np.isfinite(values)) and 0 <= zero < values.size <= 8192
            assert 0.7 < values.sum() < 1.0


@pytest.mark.parametrize("loss_db", [5.0, 20.0, 36.0])
def test_conductor_loss_has_the_known_step_response(loss_db):
    """The step response of a line with only skin effect is erfc(k / (2 sqrt(t)))."""
    response = np.fft.irfft(line_gain(np.linspace(0.0, SPB, 4096 * SPB // 2 + 1), loss_db, conductor_share=1.0))
    ui = (np.arange(64 * SPB) + 0.5) / SPB
    k = loss_db * np.log(10) / 20 * np.sqrt(2 / np.pi)
    expected = [erfc(k / (2 * np.sqrt(time))) for time in ui]
    np.testing.assert_allclose(np.cumsum(response)[:ui.size], expected, atol=0.004)


def test_dielectric_phase_belongs_to_its_loss():
    """
    The phase shift of a causal line follows from its loss (Kramers-Kronig relation):
    shift(x) = (2 x / pi) * integral of (loss(u) - loss(x)) / (u^2 - x^2) du.

    For loss(u) = u, only the difference between two frequencies is free of the unknown delay.
    """
    def shift_per_frequency(x):
        # The integrand is 1 / (u + x). Its end only adds a delay.
        u = np.geomspace(1e-9, 1e6, 200_001)
        steps = np.diff(u)
        middle = (u[1:] + u[:-1]) / 2
        return 2 / np.pi * np.sum(steps / (middle + x))

    for x in (0.01, 0.3, 4.0):
        # At 2 dB, the phase stays within half a turn, so the logarithm is unique.
        exponent, reference = (-np.log(line_gain(at, 2.0, conductor_share=0.0)) / (np.log(10) / 10) for at in (x, 1.0))
        assert exponent.real == pytest.approx(x, rel=1e-9)
        expected = shift_per_frequency(x) - shift_per_frequency(1.0)
        assert exponent.imag / x - reference.imag == pytest.approx(expected, abs=2e-3)


@pytest.mark.parametrize("loss_db", [3.0, 15.0, 36.0])
def test_nothing_arrives_before_the_signal(loss_db):
    values, zero = _response(loss_db)
    assert values.argmax() == zero and values.min() > -1e-3 * values.max()
    # One steep rise, and then a slow fall.
    assert np.all(np.diff(values[:zero + 1]) > 0) and zero < 3 * SPB
    assert values.size <= 8192 and values.size - zero > 100 * SPB


@pytest.mark.parametrize("loss_db", [5.0, 20.0, 36.0])
def test_same_pulse_as_from_s_parameters(loss_db):
    baud = 16e9
    hz = np.arange(1, 16001) * baud / 1000
    s21 = line_gain(hz / (baud / 2), loss_db) * np.exp(-2j * np.pi * hz / baud * 7.25)
    pulses = []
    for source in (build_lossy_line(loss_db).impulse_source, s21_to_impulse(check_s21(hz, s21), baud, SPB)):
        pulse = np.zeros(400 * SPB)
        start = 100 * SPB - source.impulse_zero_index
        pulse[start:start + len(source.values)] = source.values
        pulses.append(np.convolve(pulse, np.ones(SPB))[:300 * SPB])
    np.testing.assert_allclose(*pulses, atol=6e-4)


@pytest.mark.parametrize("loss_db, ratio", [(36.0, 1.0), (40.0, 4.0)])
def test_a_longer_transform_changes_little(monkeypatch, loss_db, ratio):
    before, zero = _response(loss_db, ratio)
    monkeypatch.setattr(lossy_line, "_PERIOD", 4 * lossy_line._PERIOD)
    build_lossy_line.cache_clear()
    try:
        after, new_zero = _response(loss_db, ratio)
    finally:
        build_lossy_line.cache_clear()
    first = min(zero, new_zero)
    before, after = before[zero - first:], after[new_zero - first:]
    size = min(before.size, after.size)
    assert size > 7000 and np.sum(np.abs(before[:size] - after[:size])) < 1e-3


def test_more_loss_gives_a_smaller_and_longer_pulse():
    peaks = [np.convolve(_response(loss)[0], np.ones(SPB)).max() for loss in np.arange(*LOSS_LIMITS_DB, 1.0)]
    assert np.all(np.diff(peaks) < 0) and peaks[0] > 0.8 and peaks[-1] < 0.12
