"""Statistical eye with each type of jitter alone, to show how much of the eye width each one takes."""

from dataclasses import replace
from statistics import NormalDist

from pcie_eq.models import NrzSimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = [
    "ALL_TYPES", "BREAKDOWN", "DETERMINISTIC", "DUTY_CYCLE", "NO_JITTER", "RANDOM", "breakdown_key",
    "calculate_jitter_breakdown", "total_jitter",
]

NO_JITTER, RANDOM, DETERMINISTIC, DUTY_CYCLE, ALL_TYPES = BREAKDOWN = ("none", "rj", "dj", "dcd", "all")
_FIELDS = {RANDOM: "jitter_rms", DETERMINISTIC: "jitter_dj", DUTY_CYCLE: "jitter_dcd"}


def total_jitter(config, target):
    """
    Return the total jitter of the transmitter in UI at an error rate, and the factor of the RMS value in it.

    This is the dual-Dirac formula TJ = DJ + factor * RJ. The DCD is bounded as well, so it is added to the DJ.
    """
    factor = -2 * NormalDist().inv_cdf(target)
    return config.jitter_dj + config.jitter_dcd + factor * config.jitter_rms, factor


def breakdown_key(config, stage):
    """Return a value that is equal for all settings with the same result."""
    taps = tuple(config.dfe_taps) if stage == "DFE" else ()
    return replace(config, symbols=tuple(config.symbols), dfe_taps=taps), stage


def calculate_jitter_breakdown(config, stage, targets, report=lambda done, total: None):
    """
    Return {type: StatisticalEye} for each of BREAKDOWN: without jitter, with one type alone, and with all.

    Everything else is that of the config. The sampling phase is the one with all types, so that every eye is measured
    at the same time. targets are the error rates at which the widths are compared. report(done, total) is called between the steps. An exception from it ends the calculation.
    """
    is_nrz = isinstance(config, NrzSimulationConfig)
    phase = config.sampling_phase if is_nrz else run_simulation(config).t_center_phase
    eyes, found = {}, {}
    for done, name in enumerate(BREAKDOWN):
        report(done, len(BREAKDOWN))
        kept = {field: getattr(config, field) if name in (kind, ALL_TYPES) else 0.0 for kind, field in _FIELDS.items()}
        key = tuple(kept.values())
        if key not in found:  # A type that is off has the eye without jitter.
            found[key] = calculate_statistical_eye(replace(config, **kept), stage, phase, exact_targets=targets)
        eyes[name] = found[key]
    return eyes
