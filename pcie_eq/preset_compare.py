"""Measure every TX preset under the same channel, noise, jitter, crosstalk and receiver settings."""

from dataclasses import dataclass, field, replace

import numpy as np

from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase, measure_config_channel
from pcie_eq.metrics import calculate_dfe_eye_metrics
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE, resolve_nrz_preset

__all__ = [
    "NRZ_STAGES",
    "PAM4_STAGES",
    "PresetResult",
    "SmallestOpening",
    "best_opening",
    "best_preset",
    "compare_nrz_presets",
    "compare_pam4_presets",
    "measure_nrz_stage",
    "preset_statistical_eye",
    "smallest_opening",
    "statistical_config",
]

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
    stage: str = "Channel"
    # Made by statistical_config().
    config: NrzSimulationConfig | Pam4SimulationConfig | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class SmallestOpening:
    """Statistical eye of a preset at a target error rate. For PAM4, each value is the worst of the three eyes."""
    height: float
    width_ui: float
    error_rate: float


def statistical_config(tuned, stage, phase):
    """
    Return only what decides the statistical eye, so that equal configs have equal eyes.

    The statistical eye uses random data and a given phase, and only the DFE stage uses the DFE taps.
    """
    taps = tuple(tuned.dfe_taps) if stage == "DFE" else (0.0, 0.0, 0.0)
    phase_name = "sampling_phase" if isinstance(tuned, NrzSimulationConfig) else "old_phase"
    return replace(tuned, symbols=(), dfe_taps=taps, **{phase_name: phase})


def measure_nrz_stage(result, config, stage):
    """Return the eye height, the wrong decisions and the number of measured bits of a simulation of config."""
    measured = max(0, len(result.dfe_input_samples) - NRZ_WARMUP_SYMBOLS)
    if stage == "DFE":
        return result.dfe_eye_metrics["eye_height"], result.dfe_eye_metrics["error_count"], measured
    is_ctle = stage == "CTLE"
    wave = result.ctle_wave if is_ctle else result.ch_wave
    eye = (result.ctle_eye_metrics if is_ctle else result.channel_eye_metrics)["eye_height"]
    samples = wave[config.sampling_phase::config.spb]
    errors = calculate_dfe_eye_metrics(samples, np.sign(samples), config.symbols)["error_count"]
    return eye, errors, measured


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
        eye, errors, measured = measure_nrz_stage(result, tuned, stage)
        results.append(PresetResult(
            preset=preset, tx=(pre_db, de_db), eye=eye, errors=errors, measured=measured, phase=tuned.sampling_phase,
            dfe_taps=tuple(tuned.dfe_taps) if stage == "DFE" else None,
            stage=stage, config=statistical_config(tuned, stage, tuned.sampling_phase),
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
            stage=stage, config=statistical_config(tuned, stage, result.t_center_phase),
        ))
    return results


def best_preset(results):
    """Return the result with the largest eye, or None if every eye is closed."""
    best = max(results, key=lambda result: result.eye)
    return best if best.eye > 0.0 else None


def preset_statistical_eye(result):
    """Calculate the statistical eye of a compared preset, with the receiver settings it was measured with."""
    return calculate_statistical_eye(result.config, result.stage, result.phase)


def smallest_opening(eye, target):
    """Measure a StatisticalEye at a target error rate."""
    openings = [eye.opening(index, target) for index in range(len(eye.errors))]
    return SmallestOpening(
        height=min(opening.height for opening in openings),
        width_ui=min(opening.width_ui for opening in openings),
        error_rate=max(opening.error_rate for opening in openings),
    )


def best_opening(openings):
    """Return the index of the largest height, or None if no eye reaches the target."""
    best = max(range(len(openings)), key=lambda index: openings[index].height)
    return best if openings[best].height > 0.0 else None
