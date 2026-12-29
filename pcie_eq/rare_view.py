"""
What lies between the traces of an eye and its opening at the target error rate. Without an interface.

The traces show some hundred bits. The opening is what is left after 10^12 of them. Without the bits in between, the
opening seems to have nothing to do with the gap between the traces.
"""

from dataclasses import dataclass

import numpy as np

__all__ = ["RareArea", "find_rare_area", "sharp_contour"]

# Drawn points for each calculated time, and most of the drawn voltages.
_TIMES, _MOST_ROWS = 6, 500
# The area ends where the error rate is higher than that of the shown bits by this logarithm.
_BEHIND_TRACES = 1.2


@dataclass(frozen=True)
class RareArea:
    """
    levels[time, voltage] is 1 where about one of the shown bits gets, falls with the logarithm of the error rate, and is
    0 at the target. It also falls to 0 behind the traces, where more bits get, so that there is no edge. Everything else
    is not a number. The time is counted from the sampling point.
    """
    levels: np.ndarray
    time_range: tuple[float, float]
    voltage_range: tuple[float, float]


def sharp_contour(eye, index, target):
    """
    Return StatisticalEye.contour() with pointed ends. It only has the calculated times, so it looks cut off where the eye
    closes between two of them.
    """
    times, voltages = eye.contour(index, target)
    if not times.size:
        return times, voltages
    best = np.log10(eye.errors[index].min(axis=1))
    line_x, line_y = [], []
    for part in np.split(np.arange(times.size), np.flatnonzero(np.isnan(times))):
        x, y = times[part], voltages[part]
        x, y = x[~np.isnan(x)], y[~np.isnan(x)]
        count = x.size // 2  # Along the bottom, back along the top, and to the start again.
        start, end = (_end_time(eye.offset_ui, best, np.log10(target), time, side) for time, side in ((x[0], -1), (x[count - 1], 1)))
        start_y, end_y = (y[0] + y[2 * count - 1]) / 2, (y[count - 1] + y[count]) / 2
        line_x += [start, *x[:count], end, *x[count:2 * count], start, np.nan]
        line_y += [start_y, *y[:count], end_y, *y[count:2 * count], start_y, np.nan]
    return np.array(line_x[:-1]), np.array(line_y[:-1])


def _end_time(times, best, limit, time, side):
    """Return where the lowest error rate reaches the limit between this time, which is open, and the next one."""
    inside = int(np.argmin(np.abs(times - time)))
    outside = inside + side
    if not 0 <= outside < times.size:
        return times[inside]
    part = (limit - best[inside]) / (best[outside] - best[inside])
    return times[inside] + part * (times[outside] - times[inside])


def find_rare_area(eye, target, shown_rate):
    """shown_rate is 1 divided by the number of the shown bits. Returns None if even the shown bits leave no gap."""
    # Between two eyes, each threshold belongs to the one that it fits better.
    rates = eye.errors.min(axis=0)
    if not (rates <= shown_rate).any():
        return None
    rows = np.flatnonzero((rates <= shown_rate * 10 ** _BEHIND_TRACES).any(axis=0))
    first, last = max(rows[0] - 1, 0), min(rows[-1] + 2, rates.shape[1])
    step = max(1, (last - first) // _MOST_ROWS)
    low, high = np.log10(target), np.log10(shown_rate)
    logs = np.log10(rates[:, first:last:step])
    count = logs.shape[0]
    fine = np.linspace(0, count - 1, (count - 1) * _TIMES + 1)
    before = np.minimum(fine.astype(int), count - 2)
    part = (fine - before)[:, None]
    logs = logs[before] * (1 - part) + logs[before + 1] * part
    levels = np.minimum((logs - low) / (high - low), 1.0 - (logs - high) / _BEHIND_TRACES)
    levels[levels <= 0.0] = np.nan
    volts = eye.voltage[first:last:step]
    half_time, half_volt = (eye.offset_ui[1] - eye.offset_ui[0]) / _TIMES / 2, (eye.voltage[1] - eye.voltage[0]) * step / 2
    return RareArea(
        levels, (float(eye.offset_ui[0] - half_time), float(eye.offset_ui[-1] + half_time)),
        (float(volts[0] - half_volt), float(volts[-1] + half_volt)),
    )
