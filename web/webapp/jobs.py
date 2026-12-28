"""
Calculations that take too long for the part of the page that follows the controls.

A job is packed in one worker and runs in another one, which has its own Python.
"""

import pickle

from pcie_eq.compare_view import measure_settings
from pcie_eq.eq_search import search_equalization
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.preset_compare import compare_nrz_presets, compare_pam4_presets, preset_statistical_eye, smallest_opening
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = ["compare_presets", "compare_settings", "find_best", "pack", "run", "statistical_eye", "unpack"]


def pack(function, arguments):
    return pickle.dumps((function, arguments))


def unpack(result):
    return pickle.loads(bytes(result))


def run(job, report):
    """Calculate a packed job, and return its packed result. report(done, total) is called from time to time."""
    function, arguments = pickle.loads(bytes(job))
    return pickle.dumps(function(*arguments, report))


# ---------- Calculations without a report of their own ----------

def statistical_eye(config, stage, report):
    report(0, 1)
    return calculate_statistical_eye(config, stage)


def compare_settings(config, stage, report):
    report(0, 1)
    return measure_settings(config, stage)


def compare_presets(config, stage, targets, report):
    """Return the PresetResults, and the statistical opening of each one by its target error rate."""
    report(0, 1)
    compare = compare_nrz_presets if isinstance(config, NrzSimulationConfig) else compare_pam4_presets
    results, openings = compare(config, stage), []
    for done, result in enumerate(results):
        report(done, len(results))
        eye = preset_statistical_eye(result)
        openings.append({target: smallest_opening(eye, target) for target in targets})
    return results, openings


def find_best(config, target, report):
    return search_equalization(config, target, report)[0]
