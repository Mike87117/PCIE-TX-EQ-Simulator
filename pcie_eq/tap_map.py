"""Statistical eye height for every combination of the transmitter taps C-1 and C+1."""

from dataclasses import dataclass, replace

import numpy as np

from pcie_eq.auto_tune import auto_receiver, measure_config_channel
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import SmallestOpening, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE, calc_levels, resolve_nrz_preset

__all__ = ["MAP_STEP", "MeasuredTaps", "calculate_tap_map", "map_presets", "map_taps", "tap_map_key"]

MAP_STEP = 0.02
# The sliders reach to these values. The sizes of the NRZ taps add up to less than 0.49.
_NRZ_LIMITS, _PAM4_LIMITS = (0.3, 0.3), (0.3, 0.25)
_NRZ_SUM = 0.49


@dataclass(frozen=True)
class MeasuredTaps:
    """preset is None for a cell of the map. openings holds a SmallestOpening without a width for each target."""
    cm1: float
    cp1: float
    preset: int | str | None
    phase: int
    dfe_taps: tuple[float, ...] | None
    openings: dict[float, SmallestOpening]


def _is_nrz(config):
    return isinstance(config, NrzSimulationConfig)


def map_taps(is_nrz):
    """Return (C-1, C+1) of every cell of the map."""
    first, second = (
        [-round(step * MAP_STEP, 6) + 0.0 for step in range(int(limit / MAP_STEP + 1e-9) + 1)]
        for limit in (_NRZ_LIMITS if is_nrz else _PAM4_LIMITS)
    )
    return [(cm1, cp1) for cm1 in first for cp1 in second if not is_nrz or abs(cm1) + abs(cp1) < _NRZ_SUM - 1e-9]


def map_presets(config):
    """Return {preset: (C-1, C+1)}. For PAM4, only the presets with the C-2 of the config lie on the map."""
    if _is_nrz(config):
        return {preset: tuple(resolve_nrz_preset(preset)[:2]) for preset in PCIE_PRESET_DB_TABLE}
    return {
        preset: (cm1, cp1) for preset, (cm2, cm1, cp1) in PCIE_GEN6_PRESET_TAP_TABLE.items()
        if abs(cm2 - config.cm2) < 5e-4
    }


def _with_taps(config, cm1, cp1):
    if not _is_nrz(config):
        return replace(config, cm1=cm1, cp1=cp1)
    # As the controls do it: the preshoot reaches 6 dB at a C-1 of -0.249, and does not grow further.
    pre_db, de_db = calc_levels(cm1, cp1)[4:]
    return replace(config, pre_db=float(np.clip(pre_db, 0.0, 6.0)), de_db=float(np.clip(de_db, -12.0, 0.0)))


def tap_map_key(config, stage):
    """Return a value that is equal for all configs with the same map."""
    # Only the DFE stage uses taps, and Auto sets them but keeps their number.
    taps = (0.0,) * len(config.dfe_taps) if stage == "DFE" else ()
    unused = {"dfe_taps": taps, "symbols": tuple(config.symbols)}
    if _is_nrz(config):
        unused["sampling_phase"] = 0
    return replace(_with_taps(config, 0.0, 0.0), **unused), stage


def calculate_tap_map(config, stage, targets, report=lambda done, total: None):
    """
    Return a MeasuredTaps for every cell of the map, followed by one for every preset on it.

    Each has its own automatic sampling phase, and its own automatic DFE taps for the DFE stage.
    report(done, total) is called between the steps. An exception from it ends the calculation.
    """
    points = [(None, taps) for taps in map_taps(_is_nrz(config))] + list(map_presets(config).items())
    response = measure_config_channel(config)
    results = []
    for done, (preset, (cm1, cp1)) in enumerate(points):
        report(done, len(points))
        tuned = auto_receiver(_with_taps(config, cm1, cp1), stage, response)
        phase = tuned.sampling_phase if _is_nrz(config) else run_simulation(tuned).t_center_phase
        eye = calculate_statistical_eye(tuned, stage, phase, only_sampling_point=True)
        results.append(MeasuredTaps(
            cm1, cp1, preset, phase, tuple(tuned.dfe_taps) if stage == "DFE" else None,
            {target: smallest_opening(eye, target) for target in targets},
        ))
    return results
