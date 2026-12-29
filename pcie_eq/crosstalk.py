"""
Crosstalk from one neighboring lane, for the NRZ and PAM4 teaching pipelines.

The neighbor sends its own random symbols at the same rate, with full levels and without equalization.
Only changes of its voltage couple into this lane: each transition adds a pulse with a height of
strength times the size of the transition, and a length of COUPLED_UI.

Near-end crosstalk enters directly at the receiver input. Far-end crosstalk has travelled through the
same channel as the signal. Both are added before the receiver EQ, so the CTLE acts on them. The DFE
does not know the symbols of the neighbor and cannot remove them.

The time between the two lanes is the one with the strongest crosstalk (RMS) at the sampling point,
after the CTLE. docs/CROSSTALK.md names the sources and what the model leaves out.
"""

from dataclasses import dataclass

import numpy as np

from pcie_eq.channel_config import apply_channel
from pcie_eq.channel_response import HALF_SPAN, measure_config_channel
from pcie_eq.rx_eq import apply_ctle

__all__ = ["COUPLED_UI", "FAR_END", "MAX_STRENGTH", "NEAR_END", "Crosstalk", "crosstalk_wave", "worst_crosstalk"]

NEAR_END, FAR_END = "near_end", "far_end"
MAX_STRENGTH = 0.1
COUPLED_UI = 0.25
# impairments.py uses 0 to 2. It takes another kind of numbers from stream 2, so the two stay independent. Another
# stream here would change the simulated waves of all saved settings.
_CROSSTALK_STREAM = 2


@dataclass(frozen=True)
class Crosstalk:
    """strength is the height of the coupled pulse, as a part of the neighbor's transition."""
    kind: str
    strength: float

    def __post_init__(self):
        if self.kind not in (NEAR_END, FAR_END):
            raise ValueError(f"Unknown kind of crosstalk: {self.kind!r}")
        if not 0.0 <= self.strength <= MAX_STRENGTH:
            raise ValueError(f"strength must be from 0 to {MAX_STRENGTH:g}, got {self.strength}")


def _couple(wave, crosstalk, spb):
    """Turn the neighbor's voltage into the pulses that couple into this lane."""
    length = max(1, round(COUPLED_UI * spb))
    coupled = wave.copy()
    coupled[length:] -= wave[:-length]
    return crosstalk.strength * coupled


def worst_crosstalk(config, with_ctle=True):
    """
    Return (weights, start) for the time between the lanes with the strongest crosstalk.

    The time is chosen after the CTLE. weights holds what each symbol of the neighbor with the level 1 adds
    to one sample, after the CTLE or before it. start is the time from the start of a symbol of the neighbor
    to the sample, in samples and less than 1 UI. It is the same for every sampling phase.
    """
    spb = config.spb
    source = np.zeros(2 * HALF_SPAN)
    source[HALF_SPAN] = 1.0
    if config.crosstalk.kind == FAR_END:
        source = measure_config_channel(config).impulse
    total = np.cumsum(_couple(source, config.crosstalk, spb))
    pulse = total.copy()
    pulse[spb:] -= total[:-spb]
    equalized = apply_ctle(pulse, config.ctle_gain, config.ctle_alpha, config.reference_ctle, spb)
    power = [np.sum(equalized[start::spb] ** 2) for start in range(spb)]
    start = int(np.argmax(power))
    return (equalized if with_ctle else pulse)[start::spb], (start - HALF_SPAN) % spb


def crosstalk_wave(config, channel, levels, sampling_phase, size):
    """Return the crosstalk at the receiver input for a wave of this many samples."""
    spb = config.spb
    delay = (sampling_phase - worst_crosstalk(config)[1]) % spb
    # RandomState output is frozen across NumPy versions.
    random = np.random.RandomState([config.impairment_seed, _CROSSTALK_STREAM])
    # The neighbor already sends when this wave starts, so two earlier symbols are cut off again.
    symbols = np.asarray(levels)[random.randint(len(levels), size=size // spb + 3)]
    skipped = 2 * spb - delay
    coupled = _couple(np.repeat(symbols, spb), config.crosstalk, spb)[skipped:skipped + size]
    return apply_channel(coupled, channel).values if config.crosstalk.kind == FAR_END else coupled
