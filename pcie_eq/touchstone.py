"""
Read S21 from a two-port Touchstone file (.s2p) and turn it into a channel impulse response.

The rules follow the Touchstone specifications 1.1, 2.0 and 2.1 of the IBIS Open Forum.
See docs/TOUCHSTONE_CHANNEL.md for the conversion and its limits.
"""

from dataclasses import dataclass
import os
import re

import numpy as np

from pcie_eq.impulse_csv import MAX_SAMPLES
from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = ["FULL_STOP", "MAX_POINTS", "S21Data", "check_s21", "load_touchstone", "s21_to_impulse"]

MAX_FILE_BYTES = 20_000_000
MAX_POINTS = 20_001
MIN_POINTS = 10
UNITS = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}
# A little more than 1 allows for measurement error.
MAX_GAIN = 1.05
# Frequency limits as a fraction of the symbol rate. 0.5 is the Nyquist frequency.
MAX_START = 0.05
MIN_STOP = 0.75
# Below this end frequency the missing data makes the eye clearly smaller.
FULL_STOP = 1.25
NYQUIST = 0.5
# Part of the response that may be cut off at each end, and the most that may be lost in total.
TRIM = 1e-3
MAX_LOST = 0.15
MAX_WRAPPED = 0.01


@dataclass(frozen=True, eq=False)
class S21Data:
    """Transmission from port 1 to port 2, with source and load equal to the file's reference resistance."""
    frequency_hz: np.ndarray
    s21: np.ndarray

    def loss_db(self, frequency_hz):
        """Return the insertion loss at one frequency inside the file's range."""
        gain_db = 20 * np.log10(np.maximum(np.abs(self.s21), 1e-9))
        return -float(np.interp(frequency_hz, self.frequency_hz, gain_db))


# ---------- Reading ----------

def load_touchstone(path):
    """Return the S21Data of a two-port file, or raise ValueError or OSError."""
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValueError("The file is larger than 20 MB.")
    extension = os.path.splitext(str(path))[1].lower()
    if re.fullmatch(r"\.s\d+p", extension) and extension != ".s2p":
        raise ValueError(f"This is a {extension} file. Only two-port files (.s2p) are supported.")
    # Only comments can hold non-ASCII text, so its encoding does not matter.
    with open(path, encoding="utf-8-sig", errors="replace") as file:
        unit, form, order, rows = _parse(file)

    data = np.array(rows, dtype=float)
    if not np.all(np.isfinite(data)):
        raise ValueError("The file contains a value that is not finite.")
    first = {"21_12": 3, "12_21": 5}[order]
    a, b = data[:, first], data[:, first + 1]
    with np.errstate(over="ignore", invalid="ignore"):
        if form == "RI":
            s21 = a + 1j * b
        else:
            s21 = (10 ** (a / 20) if form == "DB" else a) * np.exp(1j * np.radians(b))
        # Rounding keeps settings files short. It is far below the accuracy of any measurement.
        return check_s21(np.round(data[:, 0] * unit, 3), np.round(s21, 9))


def check_s21(frequency_hz, s21):
    """Return S21Data, or raise ValueError if the values cannot describe a passive channel."""
    frequency = np.asarray(frequency_hz, dtype=float)
    s21 = np.asarray(s21, dtype=complex)
    if not MIN_POINTS <= frequency.size <= MAX_POINTS:
        raise ValueError(f"The file has {frequency.size} frequency points. It needs {MIN_POINTS} to {MAX_POINTS}.")
    if not (np.all(np.isfinite(frequency)) and np.all(np.isfinite(s21))):
        raise ValueError("The file contains a value that is not finite.")
    if frequency[0] < 0 or np.any(np.diff(frequency) <= 0):
        raise ValueError("The frequencies must be 0 or more and must increase from line to line.")
    size = np.abs(s21)
    if size.max() > MAX_GAIN:
        where = frequency[size.argmax()] / 1e9
        raise ValueError(
            f"S21 is {size.max():.3g} at {where:.4g} GHz, which is more than 1. A passive channel cannot amplify. "
            "Check the format (DB, MA or RI) in the file's # line."
        )
    if size.max() < 1e-6:
        raise ValueError("S21 is zero. Check that the signal goes from port 1 to port 2.")
    return S21Data(frequency, s21)


def _parse(lines):
    """Return the frequency unit, number format, two-port order, and the rows of nine numbers."""
    option = None
    version = 1
    order = "21_12"
    seen = {}
    rows, pending = [], []
    reading = True
    in_information = False
    for number, line in enumerate(lines, start=1):
        line = line.split("!", 1)[0].strip()
        if not line:
            continue
        if line.startswith("#"):
            # The specification says that later option lines are ignored.
            option = option or _parse_option_line(line)
            continue
        if line.startswith("["):
            match = re.fullmatch(r"\[([^\]]*)\]\s*(.*)", line)
            if match is None:
                raise ValueError(f"Line {number} is not a valid keyword: {line[:60]}")
            name, value = " ".join(match[1].lower().split()), match[2].strip()
            if name == "begin information":
                in_information = True
            elif name == "end information":
                in_information = False
            elif name in ("noise data", "end"):
                break
            elif not in_information:
                seen[name] = [value]
                if name == "version":
                    version = 2
                elif name == "network data":
                    order = _check_keywords(seen)
            continue
        if in_information:
            continue
        cells = line.split()
        if version == 2 and "network data" not in seen:
            # The resistances of [Reference] may continue on the next lines.
            seen.setdefault("reference", []).append(line)
            continue
        if option is None:
            raise ValueError(f'Line {number} comes before the option line, which starts with "#".')
        try:
            values = [float(cell) for cell in cells]
        except ValueError:
            raise ValueError(f"Line {number} is not numeric: {line[:60]}") from None

        if version == 2:
            pending += values
            while len(pending) >= 9:
                rows.append(pending[:9])
                pending = pending[9:]
            continue
        if not reading:
            continue
        if len(values) == 5 and rows and values[0] <= rows[-1][0]:
            reading = False  # Noise parameters follow the network data.
            continue
        if len(values) != 9:
            raise ValueError(
                f"Line {number} has {len(values)} numbers. A two-port file has 9 on each line: "
                "the frequency and four pairs."
            )
        rows.append(values)

    if option is None:
        raise ValueError('The file has no option line, which starts with "#".')
    if pending:
        raise ValueError("The network data ends in the middle of a frequency point.")
    if not rows:
        raise ValueError("The file contains no network data.")
    return (*option, order, rows)


def _parse_option_line(line):
    unit, kind, form = "GHZ", "S", "MA"
    cells = line[1:].upper().split()
    while cells:
        cell = cells.pop(0)
        if cell in UNITS:
            unit = cell
        elif cell in ("S", "Y", "Z", "G", "H"):
            kind = cell
        elif cell in ("DB", "MA", "RI"):
            form = cell
        elif cell == "R":
            resistances = []
            while cells and re.match(r"[\d.+-]", cells[0]):
                resistances.append(cells.pop(0))
            _check_resistances(resistances)
        else:
            raise ValueError(f"The option line contains {cell[:20]!r}, which is not known: {line[:60]}")
    if kind != "S":
        raise ValueError(f"The file contains {kind}-parameters. Only S-parameters are supported.")
    return UNITS[unit], form


def _check_resistances(cells):
    try:
        values = [float(cell) for cell in cells]
    except ValueError:
        values = []
    if not values or not all(0 < value < np.inf for value in values):
        raise ValueError("The reference resistance must be a positive number.")
    if len(set(values)) > 1:
        raise ValueError("The two ports have different reference resistances, which is not supported.")


def _check_keywords(seen):
    """Check the keywords of a version 2 file and return its two-port order."""
    def text(name, default):
        return " ".join(seen.get(name, [default])).strip()

    if text("number of ports", "") != "2":
        raise ValueError("Only two-port files are supported.")
    if text("matrix format", "Full").lower() != "full":
        raise ValueError("Only [Matrix Format] Full is supported.")
    if "mixed-mode order" in seen:
        raise ValueError("Mixed-mode files are not supported.")
    if "reference" in seen:
        _check_resistances(text("reference", "").split())
    order = text("two-port data order", "")
    if order not in ("21_12", "12_21"):
        raise ValueError("[Two-Port Data Order] must be 21_12 or 12_21.")
    return order


# ---------- Conversion ----------

def s21_to_impulse(data, symbol_rate_hz, spb=32):
    """
    Return the channel's impulse response with spb samples per symbol, or raise ValueError.

    Its gain equals |S21| up to the Nyquist frequency. The largest sample becomes time
    zero, which removes the propagation delay.
    """
    frequency, s21 = data.frequency_hz, data.s21
    start, stop = frequency[0], frequency[-1]
    if start > MAX_START * symbol_rate_hz:
        raise ValueError(
            f"The file starts at {start / 1e9:.4g} GHz. "
            f"This data rate needs {MAX_START * symbol_rate_hz / 1e9:.4g} GHz or less."
        )
    if stop < MIN_STOP * symbol_rate_hz * (1 - 1e-6):
        raise ValueError(
            f"The file ends at {stop / 1e9:.4g} GHz. "
            f"This data rate needs {MIN_STOP * symbol_rate_hz / 1e9:.4g} GHz or more. Choose a lower data rate."
        )

    step, spectrum = _uniform_spectrum(frequency, s21)
    grid = np.arange(spectrum.size) * step
    spectrum = spectrum * _band_limit(grid / symbol_rate_hz, min(stop / symbol_rate_hz, spb / 2))
    keep = int(np.flatnonzero(spectrum)[-1]) + 1
    spectrum, grid = spectrum[:keep], grid[:keep]

    # The samples of one full period show where the response is and whether it fits.
    interval = 1.0 / (symbol_rate_hz * spb)
    count = max(int(np.ceil(1.0 / (step * interval))), 2 * keep)
    period = np.fft.irfft(spectrum, count) * count * step * interval
    peak = int(np.abs(period).argmax())
    # Most of the period comes after the peak. Its two ends meet where the response must be over.
    period = np.abs(np.roll(period, count // 8 - peak))
    edge = max(1, count // 20)
    if max(period[:edge].max(), period[-edge:].max()) > MAX_WRAPPED * period.max():
        raise ValueError(
            f"The frequency step of {step / 1e6:.4g} MHz is too large for this channel: "
            f"its response lasts longer than {1e9 / step:.3g} ns."
        )

    before = min(count // 8, 32 * spb)
    offsets = np.arange(-before, min(MAX_SAMPLES, int(1.0 / (step * interval))) - before)
    values = _evaluate(spectrum, grid, peak / (count * step), offsets, interval) * step * interval
    size = np.abs(values)
    lost = abs(spectrum[0].real - values.sum()) / max(abs(spectrum[0].real), size.max())
    if lost > MAX_LOST:
        raise ValueError(
            f"The response lasts longer than {MAX_SAMPLES / spb:.0f} UI, which is the limit. Choose a lower data rate."
        )
    running = np.cumsum(size) / size.sum()
    first = min(int(np.searchsorted(running, TRIM)), before)
    last = max(int(np.searchsorted(running, 1.0 - TRIM)), before)
    return ImpulseSourceConfig(
        source_type="user_defined",
        length=None,
        amplitude=None,
        impulse_zero_index=before - first,
        values=tuple(values[first:last + 1].tolist()),
    )


def _uniform_spectrum(frequency, s21):
    """Return S21 on the grid 0, step, 2 * step, ... and its step."""
    steps = np.diff(frequency)
    step = float(np.median(steps))
    turns = np.angle(s21[1:] * np.conj(s21[:-1]))
    weights = np.abs(s21[1:] * s21[:-1])
    if np.all(np.abs(steps - step) < 0.01 * step):
        # The average step is less sensitive to rounded frequencies.
        step = float((frequency[-1] - frequency[0]) / steps.size)
        delay = -np.angle(np.sum(s21[1:] * np.conj(s21[:-1]))) / (2 * np.pi * step)
        multiples = frequency[0] / step
        on_grid = abs(multiples - round(multiples)) < 0.01 and round(multiples) <= 1
    else:
        delay = -np.sum(weights * turns) / (2 * np.pi * np.sum(weights * steps))
        on_grid = False
    if not on_grid and np.average(np.abs(turns), weights=weights) > 2.0:
        raise ValueError(f"The frequency step of {steps.max() / 1e6:.4g} MHz is too large for this channel's delay.")

    # Without its delay S21 changes slowly, so it can be interpolated.
    slow = s21 * np.exp(2j * np.pi * frequency * delay)
    if frequency[0] > 0:
        frequency = np.concatenate([[0.0], frequency])
        slow = np.concatenate([[_extrapolate_to_dc(frequency[1:], slow)], slow])
    else:
        slow = np.concatenate([[slow[0].real], slow[1:]])
    size = min(int(round(frequency[-1] / step)), 2 * MAX_POINTS)
    step = frequency[-1] / size
    grid = np.arange(size + 1) * step
    return step, _interpolate(grid, frequency, slow) * np.exp(-2j * np.pi * grid * delay)


def _extrapolate_to_dc(frequency, slow):
    """Continue the loss to 0 Hz as a line over the square root of frequency, which suits conductor loss."""
    second = min(int(np.searchsorted(frequency, 4 * frequency[0])), frequency.size - 1)
    first_db, second_db = 20 * np.log10(np.maximum(np.abs(slow[[0, second]]), 1e-9))
    ratio = np.sqrt(frequency[second] / frequency[0])
    gain = 10 ** ((first_db - (second_db - first_db) / (ratio - 1)) / 20)
    size = abs(slow[0])
    gain = min(max(gain, size), max(1.0, size))
    return gain if slow[0].real >= 0 else -gain


def _interpolate(x, nodes, values):
    """Cubic interpolation through the four nearest nodes."""
    left = np.clip(np.searchsorted(nodes, x) - 2, 0, nodes.size - 4)
    near = left[:, None] + np.arange(4)
    result = np.zeros(x.size, dtype=complex)
    for j in range(4):
        weight = np.ones(x.size)
        for m in range(4):
            if m != j:
                weight *= (x - nodes[near[:, m]]) / (nodes[near[:, j]] - nodes[near[:, m]])
        result += weight * values[near[:, j]]
    return result


def _band_limit(frequency, stop):
    """Fade out above the Nyquist frequency, because a sudden end of the data would make the response ring."""
    start = max(NYQUIST, stop / 2)
    position = np.clip((frequency - start) / (stop - start), 0.0, 1.0)
    return 0.5 + 0.5 * np.cos(np.pi * position)


def _evaluate(spectrum, grid, center, offsets, interval):
    """Inverse Fourier transform at center + offsets * interval, split into two factors to save time."""
    block = int(np.ceil(np.sqrt(offsets.size)))
    weighted = spectrum * np.exp(2j * np.pi * grid * (center + offsets[0] * interval))
    weighted[1:] *= 2
    coarse = np.exp(2j * np.pi * np.outer(np.arange(block) * block * interval, grid)) * weighted
    fine = np.exp(2j * np.pi * np.outer(grid, np.arange(block) * interval))
    return (coarse @ fine).real.ravel()[:offsets.size]
