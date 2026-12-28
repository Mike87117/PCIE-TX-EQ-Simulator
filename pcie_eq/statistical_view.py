"""What the window of the statistical eye shows, without the drawing. The desktop program and the web page both use it."""

import numpy as np

from pcie_eq.preset_compare import smallest_opening
from pcie_eq.result_texts import format_rate

__all__ = ["density_levels", "describe_eye", "limit_bars", "voltage_end"]


def density_levels(eye, target):
    """Return the logarithm of the density, and its range from the smallest value that the target can notice."""
    lowest = np.log10(target) - 1.0
    levels = np.log10(np.maximum(eye.density, 10 ** lowest))
    return levels, (lowest, max(levels.max(), lowest + 1.0))


def voltage_end(eye, target):
    """Return the largest voltage that has to be visible."""
    return 1.05 * np.abs(eye.voltage[eye.density.max(axis=0) > target / 10]).max()


def limit_bars(opening, units):
    """
    Return (times, voltages) of the ends of two bars, an upright and a level one, as long as the limits.

    They are in the middle of the measured height and width, which are measured along these two lines. So a bar fits
    into the contour if its limit is kept.
    """
    time, voltage = np.mean(opening.offsets_ui), np.mean(opening.voltages)
    width, height = units.limit_ui / 2, units.limit_level / 2
    return (
        [0.0, 0.0, time - width, time + width], [voltage - height, voltage + height, opening.threshold, opening.threshold]
    )


def describe_eye(eye, eyes, stage, target, target_text, units):
    """Return the lines below the plots. eyes are NRZ_EYES or PAM4_EYES."""
    lines = [f"Measured after: {stage}, at an error rate of {target_text}"]
    for index, (name, *_) in enumerate(eyes):
        found = eye.opening(index, target)
        if found.height > 0.0:
            size = f"height {units.voltage(found.height)}   width {units.time(found.width_ui)}"
        else:
            elsewhere = eye.nearest_open_time(index, target)
            size = "closed" if elsewhere is None else f"closed here, but open at {elsewhere:+.2f} UI"
        lines.append(f"{name}:   {size}   Error rate at the sampling point: {format_rate(found.error_rate)}")
    lines.append(units.verdict(smallest_opening(eye, target), target))
    return [line for line in lines if line]
