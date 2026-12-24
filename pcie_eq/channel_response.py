"""
Impulse and frequency response of a channel configuration.

The response is measured by sending a unit impulse through apply_channel(), so it
always describes the channel that the simulation uses.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from pcie_eq.channel_config import ChannelConfig, apply_channel

__all__ = ["ChannelResponse", "gain_db", "measure_channel_response", "measure_config_channel"]

# Covers the longest custom or reflection response on both sides of time zero.
HALF_SPAN = 8704
FFT_SIZE = 32768
GAIN_FLOOR = 1e-5


@dataclass(frozen=True)
class ChannelResponse:
    """Frequency is in cycles per UI, so 0.5 is the Nyquist frequency of the symbol rate."""
    time_ui: np.ndarray
    impulse: np.ndarray
    frequency: np.ndarray
    gain_db: np.ndarray

    @property
    def nyquist_loss_db(self) -> float:
        return -float(np.interp(0.5, self.frequency, self.gain_db))


def gain_db(impulse):
    """Return the gain of an impulse response at the frequencies of ChannelResponse, but at least -100 dB."""
    return 20 * np.log10(np.maximum(np.abs(np.fft.rfft(impulse, FFT_SIZE)), GAIN_FLOOR))


def measure_channel_response(config: ChannelConfig, spb: int = 32) -> ChannelResponse:
    """Return the impulse response and gain of a channel. Gains stop at -100 dB."""
    wave = np.zeros(2 * HALF_SPAN)
    wave[HALF_SPAN] = 1.0
    impulse = apply_channel(wave, config).values
    gain = gain_db(impulse)
    return ChannelResponse(
        time_ui=(np.arange(impulse.size) - HALF_SPAN) / spb,
        impulse=impulse,
        frequency=np.arange(gain.size) * spb / FFT_SIZE,
        gain_db=gain,
    )


def measure_config_channel(config) -> ChannelResponse:
    """Measure the response of the channel that a simulation config uses."""
    channel = config.channel or ChannelConfig(mode="legacy_lowpass", alpha=config.channel_alpha)
    return _measure_once(channel, config.spb)


@lru_cache(maxsize=4)
def _measure_once(channel, spb):
    """The search and the comparisons need the same response many times, so it must not be changed."""
    response = measure_channel_response(channel, spb)
    for values in (response.time_ui, response.impulse, response.frequency, response.gain_db):
        values.setflags(write=False)
    return response
