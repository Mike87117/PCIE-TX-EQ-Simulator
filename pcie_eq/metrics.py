"""Eye diagram metrics core module."""

import numpy as np

from pcie_eq.pam4_rx import PAM4_LEVELS, pam4_level_index
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, sampling_phase_count, validate_sampling_phase

__all__ = [
    "NRZ_JITTER_REACH",
    "PAM4_JITTER_REACH",
    "has_jitter",
    "jitter_reach_samples",
    "calc_pam4_eye_openings_at_phase",
    "measure_pam4_openings",
    "estimate_pam4_common_t_center_phase",
    "calculate_pam4_eye_metrics",
    "summarize_pam4_openings",
    "nrz_eye_height",
    "calculate_dfe_eye_metrics",
    "calculate_nrz_eye_metrics",
    "resolve_nrz_sampling_phase",
    "calculate_eye_metrics",
]

# The eye has to stay open while the edges move by this many times the RMS jitter, and by all of the DJ and DCD. Gaussian jitter is beyond it about as
# often as the usual error rate: 1e-12 for NRZ, and 1e-6 for PAM4.
NRZ_JITTER_REACH, PAM4_JITTER_REACH = 7.0, 5.0


def has_jitter(config):
    """Return whether any type of jitter is on."""
    return max(config.jitter_rms, config.jitter_dj, config.jitter_dcd) > 0.0


def jitter_reach_samples(config, reach):
    """Return how many samples the edges can move to each side, for NRZ_JITTER_REACH or PAM4_JITTER_REACH."""
    return int(np.ceil((reach * config.jitter_rms + (config.jitter_dj + config.jitter_dcd) / 2) * config.spb))


def _worst_within_reach(lows, highs, errors, reach):
    """
    Combine each phase with the ones up to reach samples before and after it.

    An edge that comes late has the same effect as a sample taken early. lows and highs are the edges of the eyes
    for each phase in the last axis, from reach phases before the first one to reach phases after the last one.
    The thresholds stay, so every eye has to be open at the same voltages everywhere.
    """
    if reach == 0:
        return lows - highs, errors
    lows, highs, errors = (
        np.lib.stride_tricks.sliding_window_view(values, 2 * reach + 1, axis=-1) for values in (lows, highs, errors)
    )
    return lows.min(axis=-1) - highs.max(axis=-1), errors.max(axis=-1)


def measure_pam4_openings(center_samples, ref_symbols):
    """Measure the three eyes from one sample per symbol and the sent symbols."""
    invalid = {
        "valid": False,
        "upper_eye": 0.0,
        "middle_eye": 0.0,
        "lower_eye": 0.0,
        "minimum_eye": 0.0,
        "center_spread": 0.0,
        "sample_count": 0,
        "thresholds": None,
    }

    if len(center_samples) < 20:
        return invalid

    lower_band = center_samples[np.isclose(ref_symbols, -1.0)]
    mid_low_band = center_samples[np.isclose(ref_symbols, -1.0 / 3.0)]
    mid_high_band = center_samples[np.isclose(ref_symbols, 1.0 / 3.0)]
    upper_band = center_samples[np.isclose(ref_symbols, 1.0)]

    if min(
        lower_band.size,
        mid_low_band.size,
        mid_high_band.size,
        upper_band.size,
    ) < 5:
        return invalid

    bands = (lower_band, mid_low_band, mid_high_band, upper_band)
    # Bottom and top of the lower, middle and upper eye.
    edges = [(np.percentile(below, 95), np.percentile(above, 5)) for below, above in zip(bands, bands[1:])]
    lower_eye, middle_eye, upper_eye = (float(top - bottom) for bottom, top in edges)
    minimum_eye = min(upper_eye, middle_eye, lower_eye)
    center_spread = float(np.max(center_samples) - np.min(center_samples))

    return {
        "valid": True,
        "upper_eye": upper_eye,
        "middle_eye": middle_eye,
        "lower_eye": lower_eye,
        "minimum_eye": minimum_eye,
        "center_spread": center_spread,
        "sample_count": int(center_samples.size),
        "thresholds": tuple(float((bottom + top) / 2) for bottom, top in edges),
    }


def calc_pam4_eye_openings_at_phase(wave, pam4_symbols, phase, spb=32):
    """Measure the three eyes at one sampling phase, after 20 warm-up symbols."""
    phase = int(np.clip(phase, 0, sampling_phase_count(spb) - 1))
    samples = wave[20 * spb + phase::spb]
    symbols = pam4_symbols[20:]
    count = min(len(samples), len(symbols))
    return measure_pam4_openings(samples[:count], symbols[:count])


def _measure_pam4_phases(wave, pam4_symbols, spb, reach=0):
    """
    Return the smallest eye and the number of wrong decisions for every sampling phase.

    The eyes are those of calc_pam4_eye_openings_at_phase, but all phases are measured at once,
    because this runs for every change of a setting. An eye that cannot be measured is -inf.
    For reach see _worst_within_reach().
    """
    wave, symbols = np.asarray(wave, dtype=float), np.asarray(pam4_symbols, dtype=float)[20:]
    phases = np.arange(-reach, sampling_phase_count(spb) + reach)
    counts = np.array([min(len(wave[20 * spb + phase::spb]), symbols.size) for phase in phases])
    lows, highs = np.full((3, phases.size), -np.inf), np.zeros((3, phases.size))
    errors = np.zeros(phases.size, dtype=int)
    # The last symbols have no sample at the late phases, so no phase counts their errors.
    # Otherwise the late phases would have an advantage.
    shared = counts.min()
    for count in np.unique(counts):
        found = np.flatnonzero(counts == count)
        sent = symbols[:count]
        bands = [np.isclose(sent, level) for level in PAM4_LEVELS]
        if count < 20 or min(np.count_nonzero(band) for band in bands) < 5:
            continue
        samples = wave[(20 + np.arange(count))[:, None] * spb + phases[found]]
        low, high = np.array([np.percentile(samples[band], (5, 95), axis=0) for band in bands]).swapaxes(0, 1)
        lows[:, found], highs[:, found] = low[1:], high[:-1]
        thresholds = (high[:-1] + low[1:]) / 2
        decided = (samples[:shared, None, :] >= thresholds).sum(axis=1)
        errors[found] = np.count_nonzero(decided != pam4_level_index(sent[:shared])[:, None], axis=0)
    heights, errors = _worst_within_reach(lows, highs, errors, reach)
    return heights.min(axis=0), errors


def _only_fewest_errors(heights, errors):
    """
    Rule out the phases with more wrong decisions than the best one.

    The heights ignore the worst samples, so alone they would sometimes prefer a phase with errors.
    """
    heights, errors = np.array(heights, dtype=float), np.array(errors)
    is_measured = np.isfinite(heights)
    if is_measured.any():
        heights[errors > errors[is_measured].min()] = -np.inf
    return heights


def estimate_pam4_common_t_center_phase(wave, pam4_symbols, old_phase=16, spb=32, reach=0):
    """
    Return the shared sampling phase and its eye openings.

    Of the phases with the fewest wrong decisions, it is the one with the largest minimum eye.
    old_phase is kept if its eye is almost as large. With jitter, pass the wave without it, and how many samples
    the edges can move as reach. See resolve_nrz_sampling_phase. The openings are those of the given wave.
    """
    phase_update_margin = 0.002
    middle = spb // 2
    heights, errors = _measure_pam4_phases(wave, pam4_symbols, spb, reach)
    if not np.isfinite(heights).any():
        return middle, calc_pam4_eye_openings_at_phase(wave, pam4_symbols, middle, spb=spb)

    heights = _only_fewest_errors(heights, errors)
    equal = np.flatnonzero(heights >= heights.max() - 1e-6)
    phase = int(min(equal, key=lambda candidate: (abs(candidate - middle), candidate)))
    old_phase = int(np.clip(old_phase, 0, len(heights) - 1))
    if heights[phase] <= heights[old_phase] + phase_update_margin:
        phase = old_phase
    return phase, calc_pam4_eye_openings_at_phase(wave, pam4_symbols, phase, spb=spb)


def summarize_pam4_openings(openings):
    """Return the displayed eye values. All are 0 if the eyes could not be measured."""
    names = ("upper_eye", "middle_eye", "lower_eye", "minimum_eye", "center_spread")
    return {name: openings[name] if openings["valid"] else 0.0 for name in names}


def calculate_pam4_eye_metrics(wave, pam4_symbols, old_phase=16, spb=32, reach=0):
    best_phase, best_openings = estimate_pam4_common_t_center_phase(
        wave, pam4_symbols, old_phase=old_phase, spb=spb, reach=reach
    )
    return best_phase, float(best_openings["minimum_eye"]), summarize_pam4_openings(best_openings)


def _nrz_eye_edges(samples, sent):
    """The lowest sample of the sent ones and the highest one of the sent zeros, without the worst 5% of each group."""
    ones, zeros = samples[sent >= 0], samples[sent < 0]
    if ones.size == 0 or zeros.size == 0:
        return 0.0, 0.0
    return np.percentile(ones, 5), np.percentile(zeros, 95)


def nrz_eye_height(samples, sent):
    """
    Distance between the samples of sent ones and sent zeros, without the worst 5% of each group.

    0 or less means that the eye is closed. It is 0 if only one of the two levels was sent.
    All receiver stages and all Auto functions use this height, so that they can be compared.
    """
    low, high = _nrz_eye_edges(samples, sent)
    return float(low - high)


def calculate_dfe_eye_metrics(samples, decisions, reference, warmup_symbols=20):
    ref_len = min(len(samples), len(reference))
    ref_aligned = reference[:ref_len]
    samples_aligned = samples[:ref_len]
    decisions_aligned = decisions[:ref_len]

    if ref_len > warmup_symbols:
        ref_aligned = ref_aligned[warmup_symbols:]
        samples_aligned = samples_aligned[warmup_symbols:]
        decisions_aligned = decisions_aligned[warmup_symbols:]
    else:
        ref_aligned = np.array([])
        samples_aligned = np.array([])
        decisions_aligned = np.array([])

    if len(samples_aligned) > 0:
        error_count = int(np.sum(decisions_aligned != ref_aligned))
        eye_height = nrz_eye_height(samples_aligned, ref_aligned)
        margin_5pct = eye_height / 2.0
        eye_max = float(np.max(samples_aligned))
        eye_min = float(np.min(samples_aligned))
        center_spread = float(np.max(samples_aligned) - np.min(samples_aligned))
    else:
        margin_5pct = 0.0
        eye_height = 0.0
        error_count = 0
        eye_max = 0.0
        eye_min = 0.0
        center_spread = 0.0

    return {
        "eye_height": eye_height,
        "margin_5pct": margin_5pct,
        "error_count": error_count,
        "eye_max": eye_max,
        "eye_min": eye_min,
        "center_spread": center_spread,
    }


def calculate_nrz_eye_metrics(wave, eye_ui=2, spb=32, sampling_phase=None, symbols=None):
    """
    Measure the eye at the sampling phase, from every bit after the warm-up.

    Pass the sent symbols (one per spb samples of wave) to group the samples by the sent bit,
    so that a closed eye is 0 or negative. Without them only the sign of each sample is known,
    and an eye with many wrong samples can look open.
    """
    if type(eye_ui) is not int:
        raise TypeError(f"eye_ui must be exact int, got {type(eye_ui).__name__}")
    if eye_ui != 2:
        raise ValueError(f"eye_ui must be 2 under contract v1, got {eye_ui}")
    validate_sampling_phase(spb, sampling_phase)

    wave = np.asarray(wave, dtype=float)
    first = NRZ_WARMUP_SYMBOLS * spb + sampling_phase
    # The same samples as the input of the DFE. A phase after the end of the bit has none for the last one.
    samples = wave[first::spb][:max(0, len(wave) // spb - NRZ_WARMUP_SYMBOLS)]
    if samples.size == 0:
        return {
            "eye_height": 0.0,
            "margin_5pct": 0.0,
            "error_count": 0,
            "eye_max": 0.0,
            "eye_min": 0.0,
            "center_spread": 0.0,
        }

    sent = samples if symbols is None else np.asarray(symbols)[NRZ_WARMUP_SYMBOLS:][:samples.size]
    eye_height = nrz_eye_height(samples, sent)
    # From 1 UI before the first sampling point to 1 UI after the last one.
    shown = wave[first - spb:first + samples.size * spb]
    return {
        "eye_height": eye_height,
        "margin_5pct": eye_height / 2.0,
        "error_count": 0,
        "eye_max": float(np.max(shown)),
        "eye_min": float(np.min(shown)),
        "center_spread": float(np.max(samples) - np.min(samples)),
    }


def calculate_eye_metrics(wave, rx_results=None, is_dfe=False, reference_symbols=None, eye_ui=2, spb=32, sampling_phase=None):
    if is_dfe and rx_results is not None:
        samples = rx_results.get("dfe_corrected_samples", np.array([]))
        decisions = rx_results.get("dfe_decisions", np.array([]))
        reference = reference_symbols if reference_symbols is not None else np.array([])
        return calculate_dfe_eye_metrics(samples, decisions, reference)
    return calculate_nrz_eye_metrics(wave, eye_ui=eye_ui, spb=spb, sampling_phase=sampling_phase, symbols=reference_symbols)


def resolve_nrz_sampling_phase(wave, symbols, spb=32, reach=0):
    """
    Return the phase with the largest eye height, measured against the sent symbols.

    Only the phases with the fewest wrong decisions count. Comparing with the symbols matters: near phase 0 a sample can still show the
    previous bit, which gives a wide open eye but wrong decisions. Ties go to the
    phase nearest the middle of the symbol, then to the smaller phase.

    With jitter, pass the wave without it, and how many samples the edges can move as reach. The smallest eye in
    this range around each phase counts. A wave with jitter has hardly any of the rare edges that move this far.
    """
    symbols = np.asarray(symbols)
    phases = range(-reach, sampling_phase_count(spb) + reach)
    lows, highs, errors = [], [], []
    # The last bits have no sample at the late phases, so no phase counts their errors.
    # Otherwise the late phases would have an advantage.
    sent = symbols[20:len(wave[phases[-1]::spb])]
    for phase in phases:
        samples = wave[20 * spb + phase::spb]
        low, high = _nrz_eye_edges(samples[:symbols[20:].size], symbols[20:20 + samples.size])
        lows.append(low)
        highs.append(high)
        errors.append(np.count_nonzero(np.sign(samples[:sent.size]) != sent))
    heights = _only_fewest_errors(*_worst_within_reach(*map(np.array, (lows, highs, errors)), reach))
    return min(range(len(heights)), key=lambda phase: (-heights[phase], abs(phase - spb // 2), phase))
