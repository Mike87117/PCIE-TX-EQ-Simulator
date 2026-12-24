"""Eye diagram metrics core module."""

import numpy as np

from pcie_eq.sampling import select_phase_centered_trace_starts, NRZ_WARMUP_SYMBOLS

__all__ = [
    "JITTER_PHASE_TOLERANCE",
    "calc_pam4_eye_openings_at_phase",
    "estimate_pam4_common_t_center_phase",
    "calculate_pam4_eye_metrics",
    "summarize_pam4_openings",
    "count_pam4_symbol_errors",
    "calculate_dfe_eye_metrics",
    "calculate_nrz_eye_metrics",
    "resolve_nrz_sampling_phase",
    "calculate_eye_metrics",
]

# Pass this as the tolerance when jitter is on: eye heights this close to the best one count as equal.
JITTER_PHASE_TOLERANCE = 0.02


def calc_pam4_eye_openings_at_phase(wave, pam4_symbols, phase, spb=32):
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

    start = 20 * spb
    phase = int(np.clip(phase, 0, spb - 1))
    center_positions = np.arange(start + phase, len(wave), spb, dtype=int)
    center_positions = center_positions[
        (center_positions >= 0) & (center_positions < len(wave))
    ]
    if center_positions.size < 20:
        return invalid

    center_samples = wave[center_positions]
    symbol_indices = center_positions // spb
    valid_mask = symbol_indices < len(pam4_symbols)
    if np.count_nonzero(valid_mask) < 20:
        return invalid

    center_positions = center_positions[valid_mask]
    symbol_indices = symbol_indices[valid_mask]
    center_samples = wave[center_positions]
    ref_symbols = pam4_symbols[symbol_indices]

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


def _middle_of_flat_range(heights, best, tolerance):
    """Middle of the unbroken phase range around best whose heights are within this fraction of it."""
    limit = heights[best] - tolerance * abs(heights[best])
    first = last = best
    while first > 0 and heights[first - 1] >= limit:
        first -= 1
    while last < len(heights) - 1 and heights[last + 1] >= limit:
        last += 1
    return (first + last) // 2


def estimate_pam4_common_t_center_phase(wave, pam4_symbols, old_phase=16, spb=32, tolerance=0.0):
    """
    Return the shared sampling phase with the largest minimum eye, and its eye openings.

    With a tolerance above 0, return the middle of the flat range around that phase instead.
    See resolve_nrz_sampling_phase.
    """
    if tolerance > 0.0:
        best_phase, openings = estimate_pam4_common_t_center_phase(wave, pam4_symbols, old_phase, spb)
        if not openings["valid"]:
            return best_phase, openings
        every_phase = [calc_pam4_eye_openings_at_phase(wave, pam4_symbols, phase, spb=spb) for phase in range(spb)]
        heights = [found["minimum_eye"] if found["valid"] else -np.inf for found in every_phase]
        phase = _middle_of_flat_range(heights, best_phase, tolerance)
        return phase, every_phase[phase]

    phase_update_margin = 0.002
    fallback = calc_pam4_eye_openings_at_phase(wave, pam4_symbols, spb // 2, spb=spb)
    best_phase = spb // 2
    best_openings = fallback if fallback["valid"] else {
        "valid": False,
        "upper_eye": 0.0,
        "middle_eye": 0.0,
        "lower_eye": 0.0,
        "minimum_eye": 0.0,
        "center_spread": 0.0,
        "sample_count": 0,
    }
    best_score = best_openings["minimum_eye"] if best_openings["valid"] else -np.inf

    for phase in range(spb):
        openings = calc_pam4_eye_openings_at_phase(wave, pam4_symbols, phase, spb=spb)
        if not openings["valid"]:
            continue

        score = openings["minimum_eye"]
        if score > best_score + 1e-6:
            best_phase = phase
            best_openings = openings
            best_score = score
        elif abs(score - best_score) <= 1e-6:
            if abs(phase - (spb // 2)) < abs(best_phase - (spb // 2)):
                best_phase = phase
                best_openings = openings
                best_score = score

    old_phase = int(np.clip(old_phase, 0, spb - 1))
    old_openings = calc_pam4_eye_openings_at_phase(wave, pam4_symbols, old_phase, spb=spb)
    if old_openings["valid"]:
        old_score = old_openings["minimum_eye"]
        if best_score <= old_score + phase_update_margin:
            return old_phase, old_openings

    if not best_openings["valid"]:
        return spb // 2, best_openings
    return best_phase, best_openings


def summarize_pam4_openings(openings):
    """Return the displayed eye values. All are 0 if the eyes could not be measured."""
    names = ("upper_eye", "middle_eye", "lower_eye", "minimum_eye", "center_spread")
    return {name: openings[name] if openings["valid"] else 0.0 for name in names}


def count_pam4_symbol_errors(wave, pam4_symbols, phase, thresholds, spb=32, warmup_symbols=20):
    """
    Slice one sample per symbol at three thresholds and compare with the sent symbols.

    Returns the number of wrong symbols and the number of compared symbols.
    """
    count = min(len(wave) // spb, len(pam4_symbols))
    if thresholds is None or count <= warmup_symbols:
        return 0, 0
    samples = wave[phase:count * spb:spb][warmup_symbols:]
    decided = np.sum(samples[:, None] >= np.array(thresholds), axis=1)
    # Levels -1, -1/3, 1/3, 1 become 0, 1, 2, 3.
    sent = np.rint((pam4_symbols[warmup_symbols:count] + 1.0) * 1.5).astype(int)
    return int(np.count_nonzero(decided != sent)), int(sent.size)


def calculate_pam4_eye_metrics(wave, pam4_symbols, old_phase=16, spb=32, tolerance=0.0):
    best_phase, best_openings = estimate_pam4_common_t_center_phase(
        wave, pam4_symbols, old_phase=old_phase, spb=spb, tolerance=tolerance
    )
    return best_phase, float(best_openings["minimum_eye"]), summarize_pam4_openings(best_openings)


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
        signed_margin = samples_aligned * ref_aligned
        error_count = int(np.sum(decisions_aligned != ref_aligned))
        margin_5pct = float(np.percentile(signed_margin, 5))
        eye_height = margin_5pct * 2.0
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


def calculate_nrz_eye_metrics(wave, eye_ui=2, spb=32, max_traces=200, sampling_phase=None):
    if type(eye_ui) is not int:
        raise TypeError(f"eye_ui must be exact int, got {type(eye_ui).__name__}")
    if eye_ui != 2:
        raise ValueError(f"eye_ui must be 2 under contract v1, got {eye_ui}")

    sampled_starts = select_phase_centered_trace_starts(
        len(wave), spb, sampling_phase, max_traces, warmup_symbols=NRZ_WARMUP_SYMBOLS
    )
    if sampled_starts.size == 0:
        return {
            "eye_height": 0.0,
            "margin_5pct": 0.0,
            "error_count": 0,
            "eye_max": 0.0,
            "eye_min": 0.0,
            "center_spread": 0.0,
        }

    seg_len = 2 * spb
    segs = np.array([wave[s:s + seg_len] for s in sampled_starts], dtype=float)
    eye_max = float(np.max(segs))
    eye_min = float(np.min(segs))

    center_samples = segs[:, spb]
    center_spread = float(np.max(center_samples) - np.min(center_samples))
    upper = center_samples[center_samples >= 0]
    lower = center_samples[center_samples < 0]
    if upper.size > 0 and lower.size > 0:
        eye_height = float(np.percentile(upper, 5) - np.percentile(lower, 95))
    else:
        eye_height = 0.0

    return {
        "eye_height": eye_height,
        "margin_5pct": eye_height / 2.0,
        "error_count": 0,
        "eye_max": eye_max,
        "eye_min": eye_min,
        "center_spread": center_spread,
    }


def calculate_eye_metrics(wave, rx_results=None, is_dfe=False, reference_symbols=None, max_traces=200, eye_ui=2, spb=32, sampling_phase=None):
    if is_dfe and rx_results is not None:
        samples = rx_results.get("dfe_corrected_samples", np.array([]))
        decisions = rx_results.get("dfe_decisions", np.array([]))
        reference = reference_symbols if reference_symbols is not None else np.array([])
        return calculate_dfe_eye_metrics(samples, decisions, reference)
    return calculate_nrz_eye_metrics(wave, eye_ui=eye_ui, spb=spb, max_traces=max_traces, sampling_phase=sampling_phase)


def resolve_nrz_sampling_phase(wave, symbols, spb=32, tolerance=0.0):
    """
    Return the phase with the largest eye height, measured against the sent symbols.

    Comparing with the symbols matters: near phase 0 a sample can still show the
    previous bit, which gives a wide open eye but wrong decisions. Ties go to the
    phase nearest the middle of the symbol, then to the smaller phase.

    With a tolerance above 0, return the middle of the unbroken range around that phase
    where the height is within this fraction of the largest one. Use it with jitter:
    a flat eye has almost equal heights up to its edge, where rare samples are far worse.
    """
    heights = []
    for phase in range(spb):
        samples = wave[phase::spb]
        heights.append(calculate_dfe_eye_metrics(samples, np.sign(samples), symbols)["eye_height"])
    best = min(range(spb), key=lambda phase: (-heights[phase], abs(phase - spb // 2), phase))
    if tolerance <= 0.0:
        return best
    return _middle_of_flat_range(heights, best, tolerance)
