"""Search for the TX preset and the CTLE setting that give the largest statistical eye together."""

from dataclasses import dataclass, replace

from pcie_eq.auto_tune import auto_receiver
from pcie_eq.channel_response import measure_config_channel
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.preset_compare import (
    PresetResult, SmallestOpening, compare_nrz_presets, compare_pam4_presets, preset_statistical_eye, smallest_opening,
)
from pcie_eq.reference_ctle import adc_steps
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = [
    "KEPT", "SIMPLIFIED_BOOSTS", "FoundSetting", "auto_ctle", "ctle_choices", "search_equalization", "search_key",
]

# Settings between these steps gain little: at most 0.01 of height in the cases that were tried.
SIMPLIFIED_BOOSTS = tuple(step / 10 for step in range(11))
KEPT = 10


@dataclass(frozen=True)
class FoundSetting:
    """result.config holds the CTLE setting."""
    result: PresetResult
    opening: SmallestOpening


def ctle_choices(config):
    """Return the config with every setting of its CTLE type."""
    if config.reference_ctle is None:
        return [replace(config, ctle_gain=boost) for boost in SIMPLIFIED_BOOSTS]
    steps = adc_steps(config.reference_ctle.data_rate)
    return [replace(config, reference_ctle=replace(config.reference_ctle, adc_db=adc_db)) for adc_db in steps]


def auto_ctle(config, stage, target):
    """
    Return the config with the CTLE setting that gives the largest statistical eye height at the target error rate.

    The stage is "CTLE" or "DFE". Every setting gets its own automatic sampling phase, and for the DFE stage its
    own automatic taps, and these belong to the returned config.
    """
    # The channel is the same for every CTLE setting.
    response = measure_config_channel(config) if stage == "DFE" else None

    def rank(tuned):
        eye = calculate_statistical_eye(tuned, stage, only_sampling_point=True)
        return smallest_opening(eye, target).rank

    return min((auto_receiver(choice, stage, response) for choice in ctle_choices(config)), key=rank)


def search_key(config, target):
    """Return a value that is equal for all configs with the same search results."""
    first = ctle_choices(config)[0]
    if isinstance(config, NrzSimulationConfig):
        searched = {"pre_db": 0.0, "de_db": 0.0, "sampling_phase": 0}
    else:
        searched = {"cm2": 0.0, "cm1": 0.0, "cp1": 0.0, "phase_stage": "DFE"}
    base = replace(first, ctle_gain=0.0, dfe_taps=(0.0,) * len(config.dfe_taps), symbols=tuple(config.symbols), **searched)
    return base, target


def _rank(found):
    return found.opening.rank


def search_equalization(config, target, report=lambda done, total: None):
    """
    Try every preset with every setting of the CTLE, and return the best ones, the best first.

    The eye is measured after the DFE. Every combination gets its own automatic sampling phase and DFE
    taps. The height at the target error rate decides. It is calculated for all combinations, so none is
    left out by an estimate. Only the width needs the other times of the eye, and is calculated for the
    best ones.

    report(done, total) is called between the steps. An exception from it ends the search.
    """
    compare = compare_nrz_presets if isinstance(config, NrzSimulationConfig) else compare_pam4_presets
    choices = ctle_choices(config)
    total = len(choices) + KEPT

    found = []
    for done, choice in enumerate(choices):
        report(done, total)
        for result in compare(choice, "DFE"):
            eye = calculate_statistical_eye(result.config, result.stage, result.phase, only_sampling_point=True)
            found.append(FoundSetting(result, smallest_opening(eye, target)))

    best = []
    for done, setting in enumerate(sorted(found, key=_rank)[:KEPT], start=len(choices)):
        report(done, total)
        best.append(replace(setting, opening=smallest_opening(preset_statistical_eye(setting.result), target)))
    return sorted(best, key=_rank)
