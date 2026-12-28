"""What the DFE view shows, without the drawing. The desktop program and the web page both use it."""

import numpy as np

__all__ = ["SHOWN_SYMBOLS", "axis_end", "describe_isi", "first_shown_symbol", "sample_spread"]

SHOWN_SYMBOLS = 20
# A smaller change of the spread is not called more or less ISI.
_SAME_SPREAD = 0.02


def first_shown_symbol(sent, warmup):
    """Start after the warm-up, or shortly before the first change if a pattern has none for a long time."""
    changes = np.flatnonzero(np.diff(sent[warmup:]))
    start = warmup
    if changes.size and changes[0] >= SHOWN_SYMBOLS // 2:
        start += changes[0] - 3
    return int(max(0, min(start, len(sent) - SHOWN_SYMBOLS - 2)))


def sample_spread(samples, symbols):
    """Largest difference between two samples of the same symbol. Without ISI and noise it would be 0."""
    return max((float(np.ptp(samples[symbols == symbol])) for symbol in np.unique(symbols)), default=0.0)


def describe_isi(before, after):
    change = after - before
    return "Same ISI" if abs(change) <= _SAME_SPREAD * before else "Less ISI" if change < 0 else "More ISI"


def axis_end(largest):
    """
    Return the end of the voltage axis for the largest voltage, with room for the legend and the decisions.

    It follows the signal, because a lossy channel leaves only a little of it. There are only a few sizes, so that
    the axis rarely changes while a slider is moved.
    """
    needed = max(1.25 * float(largest), 1e-6)
    power = 10.0 ** np.floor(np.log10(needed))
    return next(step * power for step in (1.0, 1.4, 2.0, 3.0, 5.0, 7.0, 10.0) if step * power >= needed * (1 - 1e-9))
