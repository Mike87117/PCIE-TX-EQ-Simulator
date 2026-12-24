"""
PAM4 receiver: a DFE with four-level feedback, slicer thresholds, and error counts.

See docs/PAM4_RECEIVER.md for the sources of this model and what it leaves out.
"""

from bisect import bisect_right

import numpy as np

__all__ = [
    "PAM4_LEVELS",
    "NOMINAL_THRESHOLDS",
    "apply_pam4_dfe",
    "count_pam4_errors",
    "pam4_level_index",
    "remove_known_isi",
    "slice_pam4",
]

PAM4_LEVELS = (-1.0, -1.0 / 3.0, 1.0 / 3.0, 1.0)
# For a main cursor of 1. Used only when the thresholds cannot be measured.
NOMINAL_THRESHOLDS = (-2.0 / 3.0, 0.0, 2.0 / 3.0)
# Gray code from the lowest to the highest level: 00, 01, 11, 10. Neighbors differ by one bit.
_GRAY = np.array([0b00, 0b01, 0b11, 0b10])
_BIT_COUNT = np.array([0, 1, 1, 2])


def pam4_level_index(symbols):
    """Turn the levels -1, -1/3, 1/3 and 1 into 0, 1, 2 and 3."""
    return np.rint((np.asarray(symbols, dtype=float) + 1.0) * 1.5).astype(int)


def slice_pam4(samples, thresholds):
    """Decide the level index of each sample. A sample on a threshold belongs to the higher level."""
    return np.searchsorted(np.sort(thresholds), samples, side="right")


def remove_known_isi(samples, taps, symbols):
    """Subtract the DFE feedback for known symbols, as if every earlier decision were correct."""
    corrected = np.array(samples, dtype=float)
    for delay, tap in enumerate(taps, start=1):
        corrected[delay:] -= tap * np.asarray(symbols, dtype=float)[:corrected.size][:-delay]
    return corrected


def apply_pam4_dfe(samples, taps, thresholds):
    """
    Decide one symbol after another, and subtract what the earlier decisions predict.

        corrected[n] = samples[n] - sum over k of taps[k - 1] * decided_level[n - k]

    The feedback is the decided level (-1, -1/3, 1/3 or 1), not the sent one. A wrong
    decision therefore disturbs the next symbols, as in a real receiver.

    Returns the corrected samples and the decided level indices.
    """
    # An inverting channel gives them in descending order.
    thresholds = sorted(float(value) for value in thresholds)
    taps = [float(tap) for tap in taps]
    # Newest decision first. Zero stands for no symbol before the start.
    history = [0.0] * len(taps)
    corrected, decided = [], []
    for sample in np.asarray(samples, dtype=float).tolist():
        for tap, level in zip(taps, history):
            sample -= tap * level
        index = bisect_right(thresholds, sample)
        corrected.append(sample)
        decided.append(index)
        history = [PAM4_LEVELS[index], *history[:-1]] if taps else history
    return np.array(corrected, dtype=float), np.array(decided, dtype=int)


def count_pam4_errors(decided, sent):
    """Return the number of wrong symbols and of wrong bits. Both arguments are level indices."""
    wrong_bits = _BIT_COUNT[_GRAY[decided] ^ _GRAY[sent]]
    return int(np.count_nonzero(decided != sent)), int(wrong_bits.sum())
