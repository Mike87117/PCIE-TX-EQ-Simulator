"""NRZ sampling phase for the largest eye after a DFE that is tuned for each phase."""

import numpy as np

from pcie_eq.cursors import DFE_TAP_LIMIT
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, sampling_phase_count

__all__ = ["JITTER_REACH", "resolve_dfe_sampling_phase"]

# Gaussian jitter is beyond this many times its RMS value with a probability of 1e-12, the usual NRZ target.
JITTER_REACH = 7.0
_TAPS = 3
# Only these many phases are examined exactly. The others are far worse already with their approximate taps.
_CANDIDATES = 12
_FIRST_STEP, _LAST_STEP = 0.08, 0.005


def resolve_dfe_sampling_phase(wave, symbols, jitter_rms=0.0, spb=32):
    """
    Return the phase with the largest eye height after the DFE.

    wave is the output of the CTLE for random symbols, without noise, crosstalk and jitter. The eye has to stay
    open while the edges move by JITTER_REACH times the jitter, so the smallest height in this range counts.
    A short simulation with jitter would hardly contain such rare edges. Without jitter only the phase itself
    counts, even right before the edge of the bit.

    Ties go to the phase nearest the middle of the symbol, then to the smaller phase.
    """
    phases = np.arange(sampling_phase_count(spb))
    reach = int(np.ceil(JITTER_REACH * jitter_rms * spb))
    # The same symbols for every phase, so that no phase has an advantage.
    sent_at = np.arange(NRZ_WARMUP_SYMBOLS, (len(wave) - phases[-1] - 1 - reach) // spb + 1)
    samples = wave[np.arange(-reach, phases[-1] + reach + 1)[:, None] + spb * sent_at]
    sent = np.asarray(symbols, dtype=float)[sent_at]
    earlier = np.stack([np.asarray(symbols, dtype=float)[sent_at - 1 - tap] for tap in range(_TAPS)])

    def smallest_heights(phases, taps):
        feedback = taps @ earlier
        shifts = sorted({-reach, -(reach // 2), 0, reach // 2, reach})
        return np.min([_heights(samples[phases + reach + shift] - feedback, sent) for shift in shifts], axis=0)

    taps = _least_squares_taps(samples[phases + reach], sent, earlier)

    def order(phases, taps):
        # Rounded, so that equal heights are ties.
        return np.lexsort((phases, abs(phases - spb // 2), -np.round(smallest_heights(phases, taps), 9)))

    phases = order(phases, taps)[:_CANDIDATES]
    taps = _tune_taps(samples[phases + reach], sent, earlier, taps[phases])
    return int(phases[order(phases, taps)[0]])


def _heights(samples, sent):
    """
    The eye height of every row, without the worst 5% of each group, as in nrz_eye_height().

    A row with wrong samples gets minus their number, which is below every height without them.
    """
    ones, zeros = samples[:, sent > 0], -samples[:, sent < 0]
    lows = []
    for group in (ones, zeros):
        index = int(0.05 * (group.shape[1] - 1))
        lows.append(np.partition(group, index, axis=1)[:, index])
    errors = np.count_nonzero(ones <= 0, axis=1) + np.count_nonzero(zeros <= 0, axis=1)
    return np.where(errors > 0, -errors, lows[0] + lows[1])


def _least_squares_taps(samples, sent, earlier):
    """The taps with the smallest average error for every row, or none where the eye is larger without a DFE."""
    fit = np.linalg.lstsq(np.vstack([sent, earlier]).T, samples.T, rcond=None)[0]
    taps = np.clip(fit[1:].T, -DFE_TAP_LIMIT, DFE_TAP_LIMIT)
    is_better = _heights(samples - taps @ earlier, sent) >= _heights(samples, sent)
    return np.where(is_better[:, None], taps, 0.0)


def _tune_taps(samples, sent, earlier, taps):
    """As tune_dfe_taps(), but for all rows at once and with larger steps."""
    taps = taps.copy()
    heights = _heights(samples - taps @ earlier, sent)
    step = _FIRST_STEP
    while step >= _LAST_STEP:
        has_improved = False
        for index in range(_TAPS):
            for direction in (1, -1):
                tried = taps.copy()
                tried[:, index] = np.clip(tried[:, index] + direction * step, -DFE_TAP_LIMIT, DFE_TAP_LIMIT)
                tried_heights = _heights(samples - tried @ earlier, sent)
                is_better = tried_heights > heights + 1e-9
                if is_better.any():
                    taps[is_better], heights[is_better] = tried[is_better], tried_heights[is_better]
                    has_improved = True
        if not has_improved:
            step /= 2
    return taps
