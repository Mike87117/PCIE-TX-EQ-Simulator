"""The content of a report: what is calculated for it, its texts and its tables. Without an interface."""

from dataclasses import dataclass

from pcie_eq.models import NrzSimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import (
    best_opening, compare_nrz_presets, compare_pam4_presets, measure_nrz_stage, preset_statistical_eye, smallest_opening,
)
from pcie_eq.preset_view import preset_headers, preset_texts
from pcie_eq.report_html import Heading, Table, Text
from pcie_eq.result_texts import NRZ_EYES, PAM4_EYES, TARGETS, format_rate
from pcie_eq.statistical_eye import STAGES, StatisticalEye, calculate_statistical_eye

__all__ = ["PICTURES", "ReportResults", "calculate_report", "report_file_name", "report_parts", "report_title"]

LIMITS = (
    "This report comes from a simplified teaching model. It is not a compliance result, small differences are not "
    "meaningful, and the values are not recommended settings for real hardware."
)
# What the four pictures show. The third one needs the name of the target error rate.
PICTURES = "Waveform", "Eye diagram", "Statistical eye with the contour at {}", "Bathtub curve"


def _is_pam4(config):
    return not isinstance(config, NrzSimulationConfig)


def report_title(config):
    return f"PCIe {'PAM4' if _is_pam4(config) else 'NRZ'} Equalization Report"


def report_file_name(is_pam4):
    return f"pcie_eq_{'pam4' if is_pam4 else 'nrz'}_report.html"


@dataclass(frozen=True)
class ReportResults:
    """Everything that is calculated for the report."""
    simulation: object
    eye: StatisticalEye
    presets: list
    preset_eyes: list


def calculate_report(config, stage, phase, report):
    # The presets take almost all of the time.
    presets = (compare_pam4_presets if _is_pam4(config) else compare_nrz_presets)(config, stage)
    preset_eyes = []
    for done, result in enumerate(presets):
        report(done, len(presets))
        preset_eyes.append(preset_statistical_eye(result))
    report(len(presets), len(presets))
    return ReportResults(run_simulation(config), calculate_statistical_eye(config, stage, phase), presets, preset_eyes)


def _simulation_table(simulation, config, is_pam4, units):
    if is_pam4:
        names = ("lower_eye", "middle_eye", "upper_eye", "minimum_eye")
        return Table(headers=(
            "Measured After", *(f"{name} Eye{units.voltage_unit}" for name in ("Lower", "Middle", "Upper", "Smallest")),
            "Symbol Errors",
        ), rows=[
            [stage, *(units.voltage_cell(simulation.stages[stage].eye_metrics[name]) for name in names),
             f"{simulation.stages[stage].symbol_errors} of {simulation.measured_symbols}"]
            for stage in STAGES
        ])
    rows = []
    for stage in STAGES:
        eye, errors, measured = measure_nrz_stage(simulation, config, stage)
        rows.append([stage, units.voltage_cell(eye), f"{errors} of {measured}"])
    return Table(headers=("Measured After", f"Eye Height{units.voltage_unit}", "Bit Errors"), rows=rows)


def _statistical_table(eye, names, units):
    """Height and width of every eye at every target, and the error rate at the sampling point."""
    rows = []
    for index, name in enumerate(names):
        cells = [
            " x ".join(units.opening_cells(found)) if (found := eye.opening(index, target)).height > 0.0 else "closed"
            for target in TARGETS.values()
        ]
        rows.append([name, *cells, format_rate(found.error_rate)])
    return Table(headers=("Eye", *(f"At {target}" for target in TARGETS), "Error Rate"), rows=rows)


def report_parts(results, config, stage, *, settings, units, target_text, time, plots, statistical_plots):
    """
    Return the parts of the report.

    settings are the rows of settings_rows(), target_text names the error rate that the presets are compared at, and
    time is the text of the present time. plots and statistical_plots are two Pictures each.
    """
    is_pam4 = _is_pam4(config)
    names = [name for name, _, _ in (PAM4_EYES if is_pam4 else NRZ_EYES)]
    openings = [smallest_opening(eye, TARGETS[target_text]) for eye in results.preset_eyes]
    best = best_opening(openings)
    target = units.target
    verdict = units.verdict(smallest_opening(results.eye, target), target)
    return [
        Text(f"Created {time} with the PCIe TX/RX EQ Teaching Simulator."),
        Text(LIMITS),
        Heading("Settings"),
        Table(rows=settings),
        Heading("Simulation"),
        Text("Measured in one short sequence. An eye of 0 or less is closed. The plots show what the program showed."),
        _simulation_table(results.simulation, config, is_pam4, units),
        *plots,
        Heading("Statistical Eye"),
        Text(
            f"Measured after: {stage}. Height{units.voltage_unit} x width{units.time_unit} for endless random data, "
            "where decisions are wrong at most as often as the target error rate says. "
            "The last column is the error rate at the sampling point."
        ),
        _statistical_table(results.eye, names, units),
        *([Text(f"{verdict} These limits are for an error rate of {target:.0e}.")] if verdict else []),
        *statistical_plots,
        Heading("Preset Comparison"),
        Text(
            f"Measured after: {stage}, with the same channel, noise, jitter, crosstalk and CTLE. Every preset uses "
            f"its own automatic sampling phase{' and DFE taps' if stage == 'DFE' else ''}. Height and width are "
            f"statistical values at an error rate of {target_text}, and the largest height is the best."
            + ("" if best is not None else " No preset reaches this error rate.")
        ),
        Table(
            headers=preset_headers(stage, is_pam4, units), best=best,
            rows=[
                preset_texts(result, units.opening_cells(opening), units)
                for result, opening in zip(results.presets, openings)
            ],
        ),
    ]
