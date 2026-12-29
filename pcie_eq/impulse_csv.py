"""
Read a channel impulse response from a CSV file.

Accepted layouts, with an optional header row, blank lines and "#" comments:

- One column: sample weights spaced 1/spb UI apart.
- Two columns: evenly spaced time in UI, then the sample weight.

Weights are used as given: their sum is the channel's DC gain. The largest sample
becomes time zero, which removes the propagation delay.
"""

import os
import re

import numpy as np

from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = ["load_impulse_csv"]

MAX_FILE_BYTES = 10_000_000
# Longer responses make the convolution too slow for the sliders.
MAX_SAMPLES = 8192
MAX_ABS_SUM = 100.0
MAX_STEP_UI = 0.125


def load_impulse_csv(path, spb=32):
    """Return the ImpulseSourceConfig described by a CSV file, or raise ValueError or OSError."""
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValueError("The file is larger than 10 MB.")
    # Only the header can hold non-ASCII text, so its encoding does not matter.
    with open(path, encoding="utf-8-sig", errors="replace") as file:
        rows = _parse_rows(file)

    weights = rows[:, -1]
    if not np.any(weights):
        raise ValueError("All values are zero.")
    with np.errstate(over="ignore"):
        total = float(np.sum(np.abs(weights)))
    if total > MAX_ABS_SUM:
        raise ValueError(
            f"The values add up to {total:.3g}, which is too large. "
            "Scale them so that their sum is the channel's DC gain (1 means no loss)."
        )

    if rows.shape[1] == 1:
        values, zero_index = weights, int(np.argmax(np.abs(weights)))
    else:
        values, zero_index = _resample(rows[:, 0], weights, spb)
        if np.abs(values).max() <= 1e-9 * total:
            raise ValueError("The positive and negative values cancel each other, so no signal would be left.")

    if values.size > MAX_SAMPLES:
        raise ValueError(f"The response lasts {values.size / spb:.0f} UI. The limit is {MAX_SAMPLES / spb:.0f} UI.")
    return ImpulseSourceConfig(
        source_type="user_defined",
        length=None,
        amplitude=None,
        impulse_zero_index=zero_index,
        values=tuple(values.tolist()),
    )


def _parse_rows(lines):
    rows = []
    header_seen = False
    for number, line in enumerate(lines, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cells = [cell.strip().strip('"') for cell in re.split(r"[,;\t]", line)]
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            continue
        try:
            row = [float(cell) for cell in cells]
        except ValueError:
            if not rows and not header_seen:
                header_seen = True
                continue
            raise ValueError(f"Line {number} is not numeric: {line[:60]}") from None
        if len(row) > 2:
            raise ValueError(f"Line {number} has {len(row)} columns. Use one or two.")
        if rows and len(row) != len(rows[0]):
            raise ValueError(f"Line {number} has {len(row)} column(s), but earlier lines have {len(rows[0])}.")
        if not np.all(np.isfinite(row)):
            raise ValueError(f"Line {number} contains a value that is not finite.")
        rows.append(row)
    if not rows:
        raise ValueError("The file contains no numbers.")
    return np.array(rows, dtype=float)


def _resample(times, weights, spb):
    """Move weights onto a 1/spb UI grid, keeping their sum. Return the values and time-zero index."""
    if times.size < 2:
        raise ValueError("Two-column files need at least two rows.")
    step = (times[-1] - times[0]) / (times.size - 1)
    # Allows for times that were rounded when the file was written.
    if step <= 0 or np.any(np.abs(np.diff(times) - step) > 0.05 * step):
        raise ValueError("The time column must increase in even steps.")
    if step > MAX_STEP_UI * 1.0001:
        raise ValueError(
            f"The time step is {step:.3g} UI. The limit is {MAX_STEP_UI} UI. Check that the time column is in UI."
        )
    if times[-1] - times[0] > MAX_SAMPLES / spb:
        raise ValueError(f"The response lasts {times[-1] - times[0]:.0f} UI. The limit is {MAX_SAMPLES / spb:.0f} UI.")

    # Each weight covers one step around its time. Differences of the running sum keep the DC gain.
    offsets = np.arange(times.size + 1) * step - step / 2
    running = np.concatenate([[0.0], np.cumsum(weights)])
    before = max(0, int(np.ceil(step / 2 * spb - 0.5 - 1e-6)))
    after = int(np.ceil((offsets[-1]) * spb - 0.5 - 1e-6))
    edges = (np.arange(-before, after + 2) - 0.5) / spb
    values = np.diff(np.interp(edges, offsets, running))
    peak = int(np.argmax(np.abs(weights)))
    return values, int(round(peak * step * spb)) + before
