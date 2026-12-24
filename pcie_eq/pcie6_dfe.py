"""
Tap limits of the 16-tap DFE in the PCIe 6.0 reference receiver.

They keep one wrong decision from causing many more. See docs/PAM4_RECEIVER.md for the sources.
"""

import numpy as np

__all__ = ["FIRST_TAP_LIMIT", "PCIE6_TAPS", "WEIGHTED_SUM_LIMIT", "limit_pcie6_taps", "pcie6_tap_ratios"]

PCIE6_TAPS = 16
# Relative to the main cursor.
FIRST_TAP_LIMIT, WEIGHTED_SUM_LIMIT = 0.55, 0.85
_WEIGHTS = np.array([1.0, 1.0, 0.85, 0.60, 0.25, 0.10] + [0.05] * 10)
# The source gives the limit of each tap in volts. That a level of 1 is this voltage is an assumption.
_FULL_SCALE_V = 0.4
_LARGEST = np.array([0.4, 0.2] + [0.125] * 4 + [0.04] * 10) / _FULL_SCALE_V


def pcie6_tap_ratios(taps, main):
    """Return the first tap and the weighted sum of all taps, both relative to the main cursor."""
    sizes = np.abs(taps)
    main = max(abs(main), 1e-12)
    return float(sizes[0] / main), float(sizes @ _WEIGHTS / main)


def limit_pcie6_taps(taps, main, largest):
    """
    Return the taps within the limits that are closest to the given ones, by the sum of the squared differences.

    taps has one row of 16 taps for each main cursor in main, or is one row for a single main cursor.
    No tap is larger than largest.
    """
    taps, main = np.asarray(taps, dtype=float), np.abs(np.asarray(main, dtype=float))[..., None]
    bounds = np.broadcast_to(np.minimum(_LARGEST, largest), taps.shape).copy()
    bounds[..., :1] = np.minimum(bounds[..., :1], FIRST_TAP_LIMIT * main)
    sizes, limit = np.abs(taps), WEIGHTED_SUM_LIMIT * main

    def reduced(amount):
        return np.clip(sizes - amount * _WEIGHTS, 0.0, bounds)

    # The closest taps are all reduced by the same amount times their weight. Find the smallest amount that is enough.
    low, high = np.zeros_like(main), np.max(sizes / _WEIGHTS, axis=-1, keepdims=True)
    is_enough = reduced(low) @ _WEIGHTS[:, None] <= limit
    high = np.where(is_enough, 0.0, high)
    for _ in range(40):
        middle = (low + high) / 2
        is_enough = reduced(middle) @ _WEIGHTS[:, None] <= limit
        low, high = np.where(is_enough, low, middle), np.where(is_enough, middle, high)
    return np.sign(taps) * reduced(high)
