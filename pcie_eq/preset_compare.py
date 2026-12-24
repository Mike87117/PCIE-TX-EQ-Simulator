"""Measure every TX preset under the same channel, noise, jitter and receiver settings."""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase, measure_config_channel
from pcie_eq.metrics import calculate_dfe_eye_metrics
from pcie_eq.pipeline import run_simulation
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, select_phase_centered_trace_starts
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE, resolve_nrz_preset

__all__ = ["NRZ_STAGES", "PAM4_STAGES", "PresetResult", "best_preset", "compare_nrz_presets", "compare_pam4_presets"]

NRZ_STAGES = PAM4_STAGES = ("Channel", "CTLE", "DFE")


@dataclass(frozen=True)
class PresetResult:
    """preset is a key of the preset table. tx holds dB values for NRZ and taps for PAM4."""
    preset: int | str
    tx: tuple[float, ...]
    eye: float
    errors: int
    measured: int
    phase: int
    dfe_taps: tuple[float, ...] | None = None


def _nrz_eye_for_sent_bits(wave, config):
    """
    Eye height of the traces that the main window measures, grouped by the sent bits.

    The main window groups by the sign of each sample. Both values are equal without errors,
    but a sample on the wrong side makes a nearly closed eye look open there.
    """
    centers = config.spb + select_phase_centered_trace_starts(
        len(wave), config.spb, config.sampling_phase, config.max_traces, NRZ_WARMUP_SYMBOLS
    )
    ones = config.symbols[centers // config.spb] > 0
    if centers.size == 0 or ones.all() or not ones.any():
        return 0.0
    samples = wave[centers]
    return float(np.percentile(samples[ones], 5) - np.percentile(samples[~ones], 95))


def compare_nrz_presets(config, stage):
    """
    Measure all NRZ presets after the channel, the CTLE or the DFE.

    Each preset gets its own automatic sampling phase, and for the DFE stage its own
    automatic taps. Settings tuned for one preset would otherwise favor that preset.
    """
    if stage not in NRZ_STAGES:
        raise ValueError(f"Unknown stage: {stage}")
    response = measure_config_channel(config) if stage == "DFE" else None

    results = []
    for preset in PCIE_PRESET_DB_TABLE:
        _, _, pre_db, de_db = resolve_nrz_preset(preset)
        tuned = replace(config, pre_db=pre_db, de_db=de_db)
        tuned = replace(tuned, sampling_phase=auto_sampling_phase(tuned))
        if stage == "DFE":
            tuned = replace(tuned, dfe_taps=auto_dfe_taps(tuned, response))
        result = run_simulation(tuned)
        if stage == "DFE":
            eye = result.dfe_eye_metrics["eye_height"]
            errors = result.dfe_eye_metrics["error_count"]
        else:
            wave = result.ctle_wave if stage == "CTLE" else result.ch_wave
            eye = _nrz_eye_for_sent_bits(wave, tuned)
            samples = wave[tuned.sampling_phase::config.spb]
            errors = calculate_dfe_eye_metrics(samples, np.sign(samples), config.symbols)["error_count"]
        results.append(PresetResult(
            preset=preset, tx=(pre_db, de_db), eye=eye, errors=errors,
            measured=max(0, len(config.symbols) - NRZ_WARMUP_SYMBOLS), phase=tuned.sampling_phase,
            dfe_taps=tuple(tuned.dfe_taps) if stage == "DFE" else None,
        ))
    return results


def compare_pam4_presets(config, stage="Channel"):
    """
    Measure all PAM4 presets after the channel, the CTLE or the DFE.

    The eye is the smallest of the three. For the DFE stage, each preset gets its own automatic taps.
    """
    if stage not in PAM4_STAGES:
        raise ValueError(f"Unknown stage: {stage}")
    response = measure_config_channel(config) if stage == "DFE" else None

    results = []
    for preset, taps in PCIE_GEN6_PRESET_TAP_TABLE.items():
        cm2, cm1, cp1 = taps
        tuned = replace(config, cm2=cm2, cm1=cm1, cp1=cp1)
        if stage == "DFE":
            tuned = replace(tuned, dfe_taps=auto_pam4_dfe_taps(tuned, response))
        result = run_simulation(tuned)
        measured = result.stages[stage]
        results.append(PresetResult(
            preset=preset, tx=taps, eye=measured.eye_metrics["minimum_eye"], errors=measured.symbol_errors,
            measured=result.measured_symbols, phase=result.t_center_phase,
            dfe_taps=tuple(tuned.dfe_taps) if stage == "DFE" else None,
        ))
    return results


def best_preset(results):
    """Return the result with the largest eye, or None if every eye is closed."""
    best = max(results, key=lambda result: result.eye)
    return best if best.eye > 0.0 else None
