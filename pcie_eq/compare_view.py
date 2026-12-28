"""Comparison of two settings of one tab as a table. The desktop program and the web page both use it."""

from dataclasses import dataclass

import numpy as np

from pcie_eq.models import NrzSimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import measure_nrz_stage, smallest_opening
from pcie_eq.result_texts import format_rate
from pcie_eq.statistical_eye import FLOOR, StatisticalEye, calculate_statistical_eye

__all__ = ["Measured", "changed_settings", "measure_settings", "result_rows"]


@dataclass(frozen=True)
class Measured:
    eye: StatisticalEye
    simulated_eye: float
    errors: int
    symbols: int


def measure_settings(config, stage):
    """Return everything that is compared."""
    simulation = run_simulation(config)
    if isinstance(config, NrzSimulationConfig):
        simulated = measure_nrz_stage(simulation, config, stage)
    else:
        found = simulation.stages[stage]
        simulated = found.eye_metrics["minimum_eye"], found.symbol_errors, simulation.measured_symbols
    return Measured(calculate_statistical_eye(config, stage), *simulated)


def _change(before, after, digits, is_larger_better=True):
    """Return (text, verdict) for two numbers as they are shown. The verdict is 1 for better and -1 for worse."""
    change = round(round(after, digits) - round(before, digits), digits)
    if change == 0.0:
        return "", 0
    return f"{change:+.{digits}f}", 1 if (change > 0) == is_larger_better else -1


def _opening_change(before, after, change):
    if before.height > 0.0 and after.height > 0.0:
        return change
    if before.height > 0.0:
        return "now closed", -1
    return ("now open", 1) if after.height > 0.0 else ("", 0)


def _rate_change(before, after):
    if format_rate(before) == format_rate(after):
        return "", 0
    low, high = sorted((max(before, FLOOR), max(after, FLOOR)))
    factor = high / low
    shown = f"{factor:.1f}" if factor < 9.95 else f"{factor:.0f}" if factor < 9999.5 else f"{factor:.0e}"
    # Below the floor only a limit is known.
    limit = "over " if low <= FLOOR else ""
    return (f"{limit}{shown} times lower", 1) if after < before else (f"{limit}{shown} times higher", -1)


def _limit_row(before, after, target, old, new):
    """Tell whether each eye reaches the limits of its own data rate."""
    texts = [
        "Not checked" if not units.is_checked(target) else "Passed" if units.passes(opening) else "Not passed"
        for opening, units in ((before, old), (after, new))
    ]
    verdict = {("Not passed", "Passed"): 1, ("Passed", "Not passed"): -1}.get(tuple(texts), 0)
    return ("Eye Limits", *texts, {1: "now passed", -1: "now not passed"}.get(verdict, ""), verdict)


def result_rows(reference, current, target, is_pam4, old, new):
    """
    Return (name, reference, current, difference, verdict) for every result.

    old and new are the EyeUnits of the reference and of the current settings.
    """
    before, after = smallest_opening(reference.eye, target), smallest_opening(current.eye, target)
    smallest, errors = ("Smallest Eye ", "Symbol") if is_pam4 else ("Eye ", "Bit")
    heights, widths = zip(old.opening_cells(before), new.opening_cells(after))

    def voltage_change(first, second):
        return _change(first * old.voltage_scale, second * new.voltage_scale, new.voltage_digits)

    width_change = _change(before.width_ui * old.time_scale, after.width_ui * new.time_scale, new.time_digits)
    return [
        (f"Statistical {smallest}Height{new.voltage_unit}", *heights,
         *_opening_change(before, after, voltage_change(before.height, after.height))),
        (f"Statistical {smallest}Width{new.time_unit}", *widths, *_opening_change(before, after, width_change)),
        ("Error Rate at the Sampling Point", format_rate(before.error_rate), format_rate(after.error_rate),
         *_rate_change(before.error_rate, after.error_rate)),
        (f"Simulated {smallest}Height{new.voltage_unit}", old.voltage_cell(reference.simulated_eye),
         new.voltage_cell(current.simulated_eye), *voltage_change(reference.simulated_eye, current.simulated_eye)),
        (f"Simulated {errors} Errors", f"{reference.errors} of {reference.symbols}",
         f"{current.errors} of {current.symbols}", *_change(reference.errors, current.errors, 0, is_larger_better=False)),
        *([_limit_row(before, after, target, old, new)] if old.is_checked(target) or new.is_checked(target) else []),
    ]


def changed_settings(reference, current):
    """
    Return (name, reference, current) for every setting that is shown differently.

    Each of the two has the texts from settings_rows() and the config.
    """
    rows = [
        (name, before, after)
        for (name, before), (_, after) in zip(reference.texts, current.texts) if before != after
    ]
    # Different things can have the same description.
    names, texts = {name for name, _, _ in rows}, dict(reference.texts)
    if "Test Pattern" not in names and not np.array_equal(reference.config.symbols, current.config.symbols):
        rows.append(("Test Pattern", texts["Test Pattern"], "Another random sequence"))
    if "Channel" not in names and reference.config.channel != current.config.channel:
        rows.append(("Channel", texts["Channel"], "Another channel with the same description"))
    return rows
