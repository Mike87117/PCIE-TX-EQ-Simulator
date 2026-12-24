"""
Random noise and timing jitter for the NRZ and PAM4 teaching pipelines.

Vertical noise, added at the receiver input (after the channel, before any receiver EQ):
    wave[k] + noise_rms * g[k]            g: independent standard normal values
    The unit is that of the waveform, where the full transmitter level is 1.

Random jitter, applied to the transmitter's symbol edges:
    edge n moves from n UI to n + jitter_rms * clip(g[n], -3, 3) UI
    The bound keeps neighbouring edges apart, so this is not an unbounded Gaussian model.

Random values depend only on the seed and the position. Equal settings therefore give
equal results, and changing an RMS value scales the same pattern.
"""

import numpy as np

__all__ = ["MAX_JITTER_RMS_UI", "add_receiver_noise", "jittered_wave"]

# Three times this is 0.3 UI, so an edge never reaches the middle of a symbol.
MAX_JITTER_RMS_UI = 0.1
_JITTER_BOUND = 3.0
_NOISE_STREAM, _JITTER_STREAM = 0, 1


def _check_rms(name, value, maximum=np.inf):
    if not 0.0 <= value <= maximum or not np.isfinite(value):
        raise ValueError(f"{name} must be a finite number from 0 to {maximum:g}, got {value}")


def _standard_normal(seed, stream, count):
    # RandomState output is frozen across NumPy versions.
    return np.random.RandomState([seed, stream]).standard_normal(count)


def add_receiver_noise(wave, noise_rms, seed=0):
    """Return the wave with white Gaussian noise added."""
    _check_rms("noise_rms", noise_rms)
    if noise_rms == 0.0:
        return wave
    return wave + noise_rms * _standard_normal(seed, _NOISE_STREAM, len(wave))


def jittered_wave(levels, spb, jitter_rms, seed=0):
    """
    Repeat each level for one UI, with every edge between two levels moved in time.

    Edges can move by less than one sample: a sample that contains an edge gets the
    average of the two levels, weighted by the time spent at each.
    """
    _check_rms("jitter_rms", jitter_rms, MAX_JITTER_RMS_UI)
    wave = np.repeat(levels, spb)
    if jitter_rms == 0.0 or len(levels) < 2:
        return wave
    wave = wave.astype(float)
    normal = np.clip(_standard_normal(seed, _JITTER_STREAM, len(levels) - 1), -_JITTER_BOUND, _JITTER_BOUND)
    shift = (normal * jitter_rms * spb)[:, None]
    reach = int(np.ceil(_JITTER_BOUND * MAX_JITTER_RMS_UI * spb))
    offsets = np.arange(-reach, reach)
    # Part of each sample that lies after the moved edge, minus the same for the ideal edge.
    change = np.clip(offsets + 1 - shift, 0.0, 1.0) - (offsets >= 0)
    edges = spb * np.arange(1, len(levels))[:, None]
    wave[edges + offsets] += np.diff(levels)[:, None] * change
    return wave
