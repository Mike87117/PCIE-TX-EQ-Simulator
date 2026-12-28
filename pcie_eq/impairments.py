"""
Random noise and timing jitter for the NRZ and PAM4 teaching pipelines.

Vertical noise, added at the receiver input (after the channel, before any receiver EQ):
    wave[k] + noise_rms * g[k]            g: independent standard normal values
    The unit is that of the waveform, where the full transmitter level is 1.

Jitter, applied to the transmitter's symbol edges:
    edge n moves from n UI to n + jitter_rms * clip(g[n], -3, 3) + s[n] * dj / 2 + (-1)^n * dcd / 2 UI
    Random jitter (RJ): jitter_rms. The bound keeps neighbouring edges apart, so this is not an unbounded Gaussian model.
    Deterministic jitter (DJ): each s[n] is independently 1 or -1, as in the dual-Dirac model. dj is peak to peak.
    Duty cycle distortion (DCD): every second edge is late and the others are early. dcd is the difference.

Random values depend only on the seed and the position. Equal settings therefore give
equal results, and changing an RMS value scales the same pattern.
"""

import numpy as np

__all__ = [
    "MAX_DCD_UI", "MAX_DJ_UI", "MAX_JITTER_RMS_UI", "add_receiver_noise", "edge_sides", "jittered_wave",
]

# Together they move an edge by up to 0.3 + 0.1 + 0.1 UI, so it never passes the middle of a symbol.
MAX_JITTER_RMS_UI = 0.1
MAX_DJ_UI = MAX_DCD_UI = 0.2
_JITTER_BOUND = 3.0
_NOISE_STREAM, _JITTER_STREAM, _DJ_STREAM = 0, 1, 2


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


def edge_sides(index):
    """Return 1 for the edges before even symbols, which duty cycle distortion makes late, and -1 for the others."""
    return 1 - 2 * (np.asarray(index) % 2)


def jittered_wave(levels, spb, jitter_rms, seed=0, dj=0.0, dcd=0.0):
    """
    Repeat each level for one UI, with every edge between two levels moved in time.

    Edges can move by less than one sample: a sample that contains an edge gets the
    average of the two levels, weighted by the time spent at each.
    """
    _check_rms("jitter_rms", jitter_rms, MAX_JITTER_RMS_UI)
    _check_rms("dj", dj, MAX_DJ_UI)
    _check_rms("dcd", dcd, MAX_DCD_UI)
    wave = np.repeat(levels, spb)
    if jitter_rms == dj == dcd == 0.0 or len(levels) < 2:
        return wave
    wave = wave.astype(float)
    normal = np.clip(_standard_normal(seed, _JITTER_STREAM, len(levels) - 1), -_JITTER_BOUND, _JITTER_BOUND)
    shift = normal * jitter_rms * spb
    if dj > 0.0:
        shift += np.sign(_standard_normal(seed, _DJ_STREAM, shift.size)) * dj / 2 * spb
    if dcd > 0.0:
        shift += edge_sides(np.arange(1, len(levels))) * dcd / 2 * spb
    shift = shift[:, None]
    # At most half a symbol, so that no sample belongs to two edges.
    reach = min(spb // 2, int(np.ceil((_JITTER_BOUND * jitter_rms + (dj + dcd) / 2) * spb)))
    offsets = np.arange(-reach, reach)
    # Part of each sample that lies after the moved edge, minus the same for the ideal edge.
    change = np.clip(offsets + 1 - shift, 0.0, 1.0) - (offsets >= 0)
    edges = spb * np.arange(1, len(levels))[:, None]
    wave[edges + offsets] += np.diff(levels)[:, None] * change
    return wave
