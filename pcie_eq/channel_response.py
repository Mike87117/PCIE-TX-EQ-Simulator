"""
Impulse and frequency response of a channel configuration.

The response is measured by sending a unit impulse through apply_channel(), so it
always describes the channel that the simulation uses.
"""

from dataclasses import dataclass

import numpy as np

from pcie_eq.channel_config import ChannelConfig, apply_channel

__all__ = ["ChannelResponse", "gain_db", "measure_channel_response"]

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
