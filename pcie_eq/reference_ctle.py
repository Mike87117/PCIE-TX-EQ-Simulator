"""
The CTLE of the PCIe reference receiver, from published poles and zeros.

The filter has one adjustable value, Adc: its DC gain in dB, in steps of 1 dB. The gain near
the Nyquist frequency hardly changes, so a lower Adc means a stronger boost of high frequencies.
docs/REFERENCE_CTLE.md lists the equations, the sources, and what is uncertain about them.
"""

from dataclasses import dataclass

import numpy as np

__all__ = ["ADC_LIMITS_DB", "REFERENCE_CTLE_RATES", "ReferenceCtle", "adc_range", "adc_steps"]


@dataclass(frozen=True)
class _Design:
    """
    Values in GHz. The filter is Adc at DC, where Adc is a factor:

        H(f) = (jf + pole * Adc) / (jf + pole)          for the adjustable pole
               * product of p / (jf + p)                for the other poles
               * product of (jf + z) / z                for the zeros
    """
    symbol_rate: float
    adc_db: tuple[int, int]
    adjustable_pole: float
    poles: tuple[float, ...]
    zeros: tuple[float, ...] = ()


_DESIGNS = {
    "8 GT/s": _Design(8.0, (-12, -6), 2.0, (8.0,)),
    "16 GT/s": _Design(16.0, (-12, -6), 2.0, (16.0,)),
    "32 GT/s": _Design(32.0, (-15, -5), 9.5, (1.65 * 0.45, 28.0, 28.0), (0.45,)),
    # The zero at 7.7 GHz cancels the adjustable pole and is part of the published equation.
    "64 GT/s": _Design(32.0, (-15, -5), 7.7, (1.3 * 0.25, 22.0, 28.0, 32.0, 32.0), (0.25, 7.7)),
}
REFERENCE_CTLE_RATES = tuple(_DESIGNS)
# The lowest and highest Adc of all data rates together.
ADC_LIMITS_DB = min(design.adc_db[0] for design in _DESIGNS.values()), max(design.adc_db[1] for design in _DESIGNS.values())


def adc_range(data_rate):
    """Return the lowest and the highest Adc of a data rate in dB."""
    return _DESIGNS[data_rate].adc_db


def adc_steps(data_rate):
    """Return the Adc settings of a data rate in dB, from the weakest boost to the strongest."""
    lowest, highest = adc_range(data_rate)
    return range(highest, lowest - 1, -1)


@dataclass(frozen=True)
class ReferenceCtle:
    """One setting of the reference CTLE."""
    data_rate: str
    adc_db: int

    def __post_init__(self):
        if self.data_rate not in _DESIGNS:
            raise ValueError(f"There is no reference CTLE for {self.data_rate}.")
        if self.adc_db not in adc_steps(self.data_rate):
            lowest, highest = adc_range(self.data_rate)
            raise ValueError(f"Adc at {self.data_rate} must be a whole number from {lowest} to {highest} dB.")

    @property
    def _poles_and_zeros(self):
        design = _DESIGNS[self.data_rate]
        poles = np.array([design.adjustable_pole, *design.poles])
        zeros = np.array([design.adjustable_pole * 10 ** (self.adc_db / 20), *design.zeros])
        scale = np.prod(design.poles) / np.prod(design.zeros)
        return poles, zeros, scale

    def response(self, frequency):
        """Return the exact complex gain. frequency is in cycles per UI, like in channel_response."""
        s = 1j * np.asarray(frequency, dtype=float) * _DESIGNS[self.data_rate].symbol_rate
        poles, zeros, scale = self._poles_and_zeros
        return scale * np.prod(s[..., None] + zeros, axis=-1) / np.prod(s[..., None] + poles, axis=-1)

    def _weights(self, count, spb):
        """
        Return the output for one input sample of size 1 that is held for one sample period.

        The filter is a sum of terms r * exp(-p * t), which can be integrated exactly over
        each sample period, so a waveform made of steps is filtered without any error.
        """
        poles, zeros, scale = self._poles_and_zeros
        # Two poles are equal in some designs. Moving them apart by 0.01% each way changes the
        # gain by less than 1e-7, and gives every pole a term of its own.
        order = np.argsort(poles)
        poles = poles[order]
        for i in np.flatnonzero(np.diff(poles) == 0.0):
            poles[i:i + 2] *= 1.0 - 1e-4, 1.0 + 1e-4
        decay = 2 * np.pi * poles / _DESIGNS[self.data_rate].symbol_rate / spb
        weights = np.zeros(count)
        for i, pole in enumerate(poles):
            residue = scale * np.prod(zeros - pole) / np.prod(np.delete(poles, i) - pole)
            weights += residue / pole * -np.expm1(-decay[i]) * np.exp(-decay[i] * np.arange(count))
        return weights

    def apply(self, wave, spb=32):
        """
        Filter a waveform with spb samples per UI. It is treated as if it had its first value forever before.

        Like in simple_channel(), each output sample is the value at the end of its sample period.
        """
        wave = np.asarray(wave, dtype=float)
        if wave.size == 0:
            return wave.copy()
        size = 2 ** int(np.ceil(np.log2(2 * wave.size)))
        change = wave - wave[0]
        spectrum = np.fft.rfft(change, size) * np.fft.rfft(self._weights(wave.size, spb), size)
        return 10 ** (self.adc_db / 20) * wave[0] + np.fft.irfft(spectrum, size)[:wave.size]
