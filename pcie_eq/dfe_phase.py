"""Sampling phase for the largest eye after a DFE that is tuned for each phase."""

import numpy as np

from pcie_eq.cursors import DFE_TAP_LIMIT
from pcie_eq.metrics import NRZ_JITTER_REACH, PAM4_JITTER_REACH, jitter_reach_samples
from pcie_eq.pam4_rx import PAM4_LEVELS, pam4_level_index
from pcie_eq.pcie6_dfe import PCIE6_TAPS, limit_pcie6_taps
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, sampling_phase_count

__all__ = ["resolve_dfe_sampling_phase", "resolve_pam4_dfe_sampling_phase"]

_TAPS = 3
# Only these many phases are examined exactly. The others are far worse already with their approximate taps.
_CANDIDATES = 12
_FIRST_STEP, _LAST_STEP = 0.08, 0.005


def _samples_at_phases(wave, symbols, phases, reach, spb, tap_count=_TAPS):
    """
    Return the samples, the sent symbols, and the symbols before them for each tap.

    The rows of the samples are the phases, with reach more before the first and after the last one. All
    have the same symbols, so that no phase has an advantage.
    """
    sent_at = np.arange(NRZ_WARMUP_SYMBOLS, (len(wave) - phases[-1] - 1 - reach) // spb + 1)
    samples = wave[np.arange(-reach, phases[-1] + reach + 1)[:, None] + spb * sent_at]
    symbols = np.asarray(symbols, dtype=float)
    return samples, symbols[sent_at], symbols[sent_at - 1 - np.arange(tap_count)[:, None]]


def _shifts(reach):
    """The edge movements that are examined."""
    return sorted({-reach, -(reach // 2), 0, reach // 2, reach})


def _nearest_middle_order(heights, phases, spb):
    """Sort by the height, then by the distance from the middle of the symbol. Rounded, so that equal heights are ties."""
    return np.lexsort((phases, abs(phases - spb // 2), -np.round(heights, 9)))


def resolve_dfe_sampling_phase(wave, symbols, jitter_rms=0.0, spb=32):
    """
    Return the phase with the largest eye height after the DFE.

    wave is the output of the CTLE for random symbols, without noise, crosstalk and jitter. The eye has to stay
    open while the edges move by NRZ_JITTER_REACH times the jitter, so the smallest height in this range counts.
    A short simulation with jitter would hardly contain such rare edges. Without jitter only the phase itself
    counts, even right before the edge of the bit.

    Ties go to the phase nearest the middle of the symbol, then to the smaller phase.
    """
    phases = np.arange(sampling_phase_count(spb))
    reach = jitter_reach_samples(jitter_rms, spb, NRZ_JITTER_REACH)
    samples, sent, earlier = _samples_at_phases(wave, symbols, phases, reach, spb)

    def smallest_heights(phases, taps):
        feedback = taps @ earlier
        return np.min([_heights(samples[phases + reach + shift] - feedback, sent) for shift in _shifts(reach)], axis=0)

    taps = _least_squares_taps(samples[phases + reach], sent, earlier)

    def order(phases, taps):
        return _nearest_middle_order(smallest_heights(phases, taps), phases, spb)

    phases = order(phases, taps)[:_CANDIDATES]
    taps = _tune_taps(samples[phases + reach], sent, earlier, taps[phases])
    return int(phases[order(phases, taps)[0]])


def resolve_pam4_dfe_sampling_phase(wave, symbols, jitter_rms=0.0, spb=32, tap_count=_TAPS):
    """
    Return the phase with the largest minimum eye after the DFE, of the phases with the fewest wrong symbols.

    wave is the output of the CTLE for random symbols, without noise, crosstalk and jitter. The transmitter is
    a linear filter, so the taps with the smallest average error need no search. 16 taps keep the limits of the
    PCIe 6.0 reference receiver. With jitter, the eyes have to stay
    open at fixed thresholds while the edges move by PAM4_JITTER_REACH times the jitter.

    Ties are resolved as for NRZ. If the eyes cannot be measured, the result is the middle of the symbol.
    """
    phases = np.arange(sampling_phase_count(spb))
    reach = jitter_reach_samples(jitter_rms, spb, PAM4_JITTER_REACH)
    samples, sent, earlier = _samples_at_phases(np.asarray(wave, dtype=float), symbols, phases, reach, spb, tap_count)
    groups = [np.isclose(sent, level) for level in PAM4_LEVELS]
    if sent.size < 20 or min(np.count_nonzero(group) for group in groups) < 5:
        return spb // 2

    feedback = _fit_taps(samples[phases + reach], sent, earlier) @ earlier
    moved = [samples[phases + reach + shift] - feedback for shift in _shifts(reach)]
    # Per movement, level and phase, without the worst 5% as in measure_pam4_openings().
    lows, highs = np.moveaxis(
        [[np.percentile(values[:, group], (5, 95), axis=1) for group in groups] for values in moved], 2, 0
    )
    thresholds = (highs[:, :-1] + lows[:, 1:]) / 2
    errors = [
        np.count_nonzero((values >= limits[:, :, None]).sum(axis=0) != pam4_level_index(sent), axis=1)
        for values, limits in zip(moved, thresholds)
    ]
    heights = (lows[:, 1:].min(axis=0) - highs[:, :-1].max(axis=0)).min(axis=0)
    errors = np.max(errors, axis=0)
    phases = phases[errors == errors.min()]
    return int(phases[_nearest_middle_order(heights[phases], phases, spb)[0]])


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


def _fit_taps(samples, sent, earlier):
    """The taps with the smallest average error for every row, within their limits."""
    fit = np.linalg.lstsq(np.vstack([sent, earlier]).T, samples.T, rcond=None)[0]
    if len(earlier) == PCIE6_TAPS:
        return limit_pcie6_taps(fit[1:].T, fit[0], DFE_TAP_LIMIT)
    return np.clip(fit[1:].T, -DFE_TAP_LIMIT, DFE_TAP_LIMIT)


def _least_squares_taps(samples, sent, earlier):
    """The taps of _fit_taps(), or none where the eye is larger without a DFE."""
    taps = _fit_taps(samples, sent, earlier)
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
