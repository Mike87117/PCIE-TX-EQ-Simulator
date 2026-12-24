"""
Pulse cursors: how much each transmitted symbol adds to one receiver sample.

    sample[n] = sum over k of cursor[k] * symbol[n - k]

Cursor 0 is the main cursor. Negative k are pre-cursors (later symbols) and
positive k are post-cursors (earlier symbols), which a DFE can subtract.
"""

from itertools import product

import numpy as np

from pcie_eq.channel_response import HALF_SPAN, ChannelResponse
from pcie_eq.metrics import nrz_eye_height
from pcie_eq.pcie6_dfe import PCIE6_TAPS, limit_pcie6_taps
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.tx_eq import constrain_gen6_taps, tx_eq_levels

__all__ = ["DFE_TAP_LIMIT", "nrz_tx_taps", "pam4_tx_taps", "measure_cursors", "apply_dfe_to_cursors", "ideal_dfe_taps", "ideal_pam4_dfe_taps",
           "tune_dfe_taps"]

DFE_TAP_LIMIT = 0.5


def nrz_tx_taps(pre_db, de_db):
    """
    Best linear fit of tx_eq_levels() for random bits, as {symbol offset: coefficient}.

    The NRZ transmitter picks one of three levels and is not a linear filter. Averaging
    over all eight 3-bit patterns gives the exact least-squares coefficients.
    """
    patterns = np.array(list(product((-1.0, 1.0), repeat=3)))
    levels = np.array([tx_eq_levels(bits, pre_db, de_db)[1] for bits in patterns])
    return {offset: float(np.mean(levels * patterns[:, offset + 1])) for offset in (-1, 0, 1)}


def pam4_tx_taps(cm2, cm1, cp1):
    """Coefficients of gen6_pam4_fir(), as {symbol offset: coefficient}."""
    cm2, cm1, cp1 = constrain_gen6_taps(cm2, cm1, cp1)
    return {-1: cp1, 0: 1.0 - abs(cm2) - abs(cm1) - abs(cp1), 1: cm1, 2: cm2}


def measure_cursors(response: ChannelResponse, tx_taps, phase, spb=32, ctle_gain=0.0, ctle_alpha=0.08, reference_ctle=None):
    """Return {k: cursor} at a sampling phase, for every k that the measured response covers."""
    impulse = apply_ctle(response.impulse, ctle_gain, ctle_alpha, reference_ctle, spb)
    step = np.concatenate([[0.0], np.cumsum(impulse)])
    reach = HALF_SPAN // spb - 4
    margin = max(abs(offset) for offset in tx_taps)
    # Response to one symbol that is held for one UI.
    ends = HALF_SPAN + phase + 1 + spb * np.arange(-reach - margin, reach + margin + 1)
    held = step[ends] - step[ends - spb]
    size = 2 * reach + 1
    total = sum(tap * held[margin + offset:margin + offset + size] for offset, tap in tx_taps.items())
    return dict(zip(range(-reach, reach + 1), total.tolist()))


def ideal_dfe_taps(cursors, count=3):
    """DFE taps that cancel the first post-cursors, within the tap limit."""
    return [float(np.clip(cursors[k], -DFE_TAP_LIMIT, DFE_TAP_LIMIT)) for k in range(1, count + 1)]


def ideal_pam4_dfe_taps(cursors, count):
    """
    As ideal_dfe_taps(), with the three decimals that the sliders and boxes can show.

    16 taps also keep the limits of the PCIe 6.0 reference receiver. Taps that these reduce are rounded down.
    """
    if count != PCIE6_TAPS:
        return [round(tap, 3) for tap in ideal_dfe_taps(cursors, count)]
    ideal = np.array([cursors[k] for k in range(1, count + 1)])
    taps = limit_pcie6_taps(ideal, cursors[0], DFE_TAP_LIMIT)
    is_reduced = np.abs(taps) < np.abs(ideal)
    return np.where(is_reduced, np.trunc(taps * 1000 + np.sign(taps) * 1e-6) / 1000, np.round(taps, 3)).tolist()


def tune_dfe_taps(samples, symbols, start, warmup_symbols=20):
    """
    Adjust DFE taps to maximize the eye height for known random NRZ symbols.

    Cursor taps minimize the average error. That can shrink the eye when the TX EQ
    already compensates well, because the NRZ transmitter is not a linear filter.
    The search starts from the better of the given taps and no DFE, so for these
    samples the result is never worse than either.
    """
    n = np.arange(max(warmup_symbols, len(start)), min(len(symbols), len(samples)))
    earlier = np.stack([symbols[n - 1 - i] for i in range(len(start))], axis=1)

    def height(taps):
        return nrz_eye_height(samples[n] - earlier @ taps, symbols[n])

    best = max((np.zeros(len(start)), np.array(start, dtype=float)), key=height)
    best_height = height(best)
    step = 0.08
    while step > 0.001:
        improved = False
        for index, direction in product(range(len(best)), (1, -1)):
            candidate = best.copy()
            candidate[index] = np.clip(candidate[index] + direction * step, -DFE_TAP_LIMIT, DFE_TAP_LIMIT)
            candidate_height = height(candidate)
            if candidate_height > best_height + 1e-9:
                best, best_height, improved = candidate, candidate_height, True
        if not improved:
            step /= 2
    return best.tolist()


def apply_dfe_to_cursors(cursors, taps):
    """Cursors after a DFE whose decisions are all correct."""
    return {k: value - taps[k - 1] if 1 <= k <= len(taps) else value for k, value in cursors.items()}
