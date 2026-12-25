"""
Impulse response of a lossy transmission line, given only by its loss at the Nyquist frequency.

See docs/LOSSY_LINE.md for the formulas, where they come from, and their limits.
"""

from functools import lru_cache

import numpy as np

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.impulse_csv import MAX_SAMPLES
from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = ["CONDUCTOR_SHARE", "LOSS_LIMITS_DB", "build_lossy_line", "line_gain", "loss_at_ratio"]

LOSS_LIMITS_DB = (3.0, 40.0)
# Part of the loss at the Nyquist frequency that comes from the conductor. The rest comes from the dielectric.
CONDUCTOR_SHARE = 0.5
# Length of the inverse Fourier transform in symbols. The slow end of the response wraps around, and is
# negligible after this time.
_PERIOD = 4096
# The response starts at this part of its largest sample, and ends where this part of its total size is left.
_START, _END = 1e-4, 1e-3


def line_gain(frequency, loss_db, conductor_share=CONDUCTOR_SHARE):
    """
    Return the complex gain of the line without its delay. frequency is in units of the Nyquist frequency.

    The conductor loss grows with the square root of the frequency, and the dielectric loss with the frequency.
    A line cannot have only a loss: each one also delays some frequencies more than others. Without these
    phases, the response would start before the signal arrives.
    """
    x = np.asarray(frequency, dtype=float)
    nepers = loss_db * np.log(10) / 20
    conductor = (1 + 1j) * np.sqrt(x)
    dielectric = x - 2j / np.pi * x * np.log(np.where(x > 0, x, 1.0))
    return np.exp(-nepers * (conductor_share * conductor + (1 - conductor_share) * dielectric))


def loss_at_ratio(loss_db, ratio):
    """Return the loss of the line at this multiple of the frequency at which it has loss_db."""
    return loss_db * (CONDUCTOR_SHARE * np.sqrt(ratio) + (1 - CONDUCTOR_SHARE) * ratio)


# Enough for every step of the slider. A sweep asks for the same lines again after each change.
@lru_cache(maxsize=128)
def build_lossy_line(loss_db, spb=32, rate_ratio=1.0):
    """
    Return the channel of a line. Its largest sample is time zero.

    The line has this loss at the Nyquist frequency of one symbol rate, and is used at rate_ratio times this rate.
    """
    loss = loss_at_ratio(loss_db, rate_ratio)
    # At a higher rate, the slow end lasts for more symbols.
    period = _PERIOD if loss <= LOSS_LIMITS_DB[1] else 4 * _PERIOD
    # At a lower rate, the highest frequency of the samples is hardly weakened. Finer samples avoid ringing.
    fine = 1 if loss >= LOSS_LIMITS_DB[0] else 8
    # The highest frequency is spb / 2 times the symbol rate, which is spb times the Nyquist frequency.
    gain = line_gain(np.linspace(0.0, spb * fine, period * spb * fine // 2 + 1) * rate_ratio, loss_db)
    response = np.fft.irfft(gain)
    if fine > 1:
        # Start each sample at a multiple of the fine ones before the response, which begins near time zero.
        response = np.roll(response, spb * fine).reshape(-1, fine).sum(axis=1)
    # Most of the period comes after the largest sample.
    before = MAX_SAMPLES // 8
    values = np.roll(response, before - int(response.argmax()))[:MAX_SAMPLES]
    small = np.flatnonzero(values[:before] < _START * values[before])
    first = int(small[-1]) + 1 if small.size else 0
    size = np.abs(values[first:])
    last = first + int(np.searchsorted(np.cumsum(size), (1.0 - _END) * size.sum()))
    source = ImpulseSourceConfig(
        source_type="user_defined", length=None, amplitude=None,
        impulse_zero_index=before - first, values=tuple(values[first:last + 1].tolist()),
    )
    return ChannelConfig(mode="impulse_response", impulse_source=source)
