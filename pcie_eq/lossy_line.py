"""
Impulse response of a lossy transmission line, given only by its loss at the Nyquist frequency.

See docs/LOSSY_LINE.md for the formulas, where they come from, and their limits.
"""

from functools import lru_cache

import numpy as np

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.impulse_csv import MAX_SAMPLES
from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = ["CONDUCTOR_SHARE", "LOSS_LIMITS_DB", "build_lossy_line", "line_gain"]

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


# Enough for every step of the slider. A sweep asks for the same lines again after each change.
@lru_cache(maxsize=128)
def build_lossy_line(loss_db, spb=32):
    """Return the channel with this loss at the Nyquist frequency. Its largest sample is time zero."""
    # The highest frequency is spb / 2 times the symbol rate, which is spb times the Nyquist frequency.
    gain = line_gain(np.linspace(0.0, spb, _PERIOD * spb // 2 + 1), loss_db)
    response = np.fft.irfft(gain)
    # Most of the period comes after the largest sample.
    before = MAX_SAMPLES // 8
    values = np.roll(response, before - int(response.argmax()))[:MAX_SAMPLES]
    first = int(np.flatnonzero(values[:before] < _START * values[before])[-1]) + 1
    size = np.abs(values[first:])
    last = first + int(np.searchsorted(np.cumsum(size), (1.0 - _END) * size.sum()))
    source = ImpulseSourceConfig(
        source_type="user_defined", length=None, amplitude=None,
        impulse_zero_index=before - first, values=tuple(values[first:last + 1].tolist()),
    )
    return ChannelConfig(mode="impulse_response", impulse_source=source)
