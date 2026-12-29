"""
Read a two-port (.s2p) or four-port (.s4p) Touchstone file and turn its transmission into a
channel impulse response. A four-port file is used as a differential pair. The reflections of the
file are kept for the impedance profile in tdr.py.

The rules follow the Touchstone specifications 1.1, 2.0 and 2.1 of the IBIS Open Forum.
See docs/TOUCHSTONE_CHANNEL.md for the conversion and its limits.
"""

from dataclasses import dataclass
import os
import re

import numpy as np

from pcie_eq.impulse_csv import MAX_SAMPLES
from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = [
    "FULL_STOP", "MAX_POINTS", "PORT_PAIRS", "S21Data", "check_s21", "extrapolate_transmission", "interpolate",
    "load_touchstone", "resample", "s21_to_impulse", "transmission_delay",
]

MAX_FILE_BYTES = 20_000_000
MAX_POINTS = 20_001
MIN_POINTS = 10
UNITS = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}
# Which input leads to which output in a four-port file. The first line is the positive one.
PORT_PAIRS = ("1→2, 3→4", "1→3, 2→4", "1→4, 2→3")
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
    """
    Transmission through a channel whose source and load equal the file's reference resistance.

    A two-port file has one curve, S21, and no port pairs. A four-port file has two curves:
    the differential transmission SDD21 for the first and the second entry of PORT_PAIRS.
    reflections holds S11 and S22, or SDD11 and SDD22, for each curve. It is empty if they are not known.
    reference_ohm belongs to these, so it is the differential resistance for a four-port file.
    """
    frequency_hz: np.ndarray
    curves: tuple[np.ndarray, ...]
    port_pairs: str | None = None
    reflections: tuple[tuple[np.ndarray, np.ndarray], ...] = ()
    reference_ohm: float | None = None

    @property
    def s21(self):
        """The curve in use. It is SDD21 for a four-port file."""
        if self.port_pairs == PORT_PAIRS[2]:
            # Swapping the two output ports of the second entry only changes the sign.
            return -self.curves[1]
        return self.curves[1 if self.port_pairs == PORT_PAIRS[1] else 0]

    @property
    def reflection(self):
        """(S11, S22) of the port pairs in use, or None. Swapping two output ports does not change SDD22."""
        if not self.reflections:
            return None
        return self.reflections[0 if self.port_pairs in (None, PORT_PAIRS[0]) else 1]

    def with_port_pairs(self, port_pairs):
        """Return the same file with other port pairs, or raise ValueError."""
        return check_s21(
            self.frequency_hz, *self.curves, port_pairs=port_pairs, reflections=self.reflections,
            reference_ohm=self.reference_ohm,
        )

    def loss_db(self, frequency_hz):
        """Return the insertion loss at one frequency inside the file's range."""
        gain_db = 20 * np.log10(np.maximum(np.abs(self.s21), 1e-9))
        return -float(np.interp(frequency_hz, self.frequency_hz, gain_db))


# ---------- Reading ----------

def load_touchstone(path):
    """Return the S21Data of a two-port or four-port file, or raise ValueError or OSError."""
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValueError("The file is larger than 20 MB.")
    extension = os.path.splitext(str(path))[1].lower()
    if re.fullmatch(r"\.s\d+p", extension) and extension not in (".s2p", ".s4p"):
        raise ValueError(f"This is a {extension} file. Only .s2p and .s4p files are supported.")
    # Only comments can hold non-ASCII text, so its encoding does not matter.
    with open(path, encoding="utf-8-sig", errors="replace") as file:
        unit, form, resistance, ports, order, rows = _parse(file, 4 if extension == ".s4p" else 2)

    data = np.array(rows, dtype=float)
    if not np.all(np.isfinite(data)):
        raise ValueError("The file contains a value that is not finite.")
    # Rounding keeps settings files short. It is far below the accuracy of any measurement.
    frequency = np.round(data[:, 0] * unit, 3)
    a, b = data[:, 1::2], data[:, 2::2]
    with np.errstate(over="ignore", invalid="ignore"):
        if form == "RI":
            pairs = a + 1j * b
        else:
            pairs = (10 ** (a / 20) if form == "DB" else a) * np.exp(1j * np.radians(b))
        if ports == 2:
            s21, s11, s22 = (np.round(pairs[:, column], 9) for column in (1 if order == "21_12" else 2, 0, 3))
            return check_s21(frequency, s21, reflections=((s11, s22),), reference_ohm=resistance)
        s = pairs.reshape(-1, 4, 4)
        _check_power(frequency, s)
        ends = (((1, 3), (2, 4)), ((1, 2), (3, 4)))
        return check_s21(
            frequency, *(np.round(_differential(s, near, far), 9) for near, far in ends),
            port_pairs=_find_port_pairs(frequency, s),
            reflections=tuple(tuple(np.round(_differential(s, end, end), 9) for end in pair) for pair in ends),
            reference_ohm=2 * resistance,
        )


def _check_power(frequency, s):
    """
    Raise ValueError if more power comes out of the network than one port sends in.

    SDD21 alone does not show a wrong format: wrong values close to 1 cancel each other.
    """
    amplitude = np.sqrt(np.sum(np.abs(s) ** 2, axis=1))
    if np.nanmax(amplitude) > MAX_GAIN:
        point, port = np.unravel_index(np.nanargmax(amplitude), amplitude.shape)
        raise ValueError(
            f"At {frequency[point] / 1e9:.4g} GHz, more power comes out of the network than port {port + 1} sends in. "
            "A passive channel cannot amplify. Check the format (DB, MA or RI) in the file's # line."
        )


def _differential(s, inputs, outputs):
    """SDD21 of a four-port network, or SDD11 if both pairs are equal. The first port of each pair is the positive one."""
    (in_p, in_n), (out_p, out_n) = inputs, outputs
    return (
        s[:, out_p - 1, in_p - 1] - s[:, out_p - 1, in_n - 1] - s[:, out_n - 1, in_p - 1] + s[:, out_n - 1, in_n - 1]
    ) / 2


def _find_port_pairs(frequency, s):
    """Return the entry of PORT_PAIRS whose lines pass the most signal at low frequencies, where coupling is weak."""
    low = max(5, int(np.searchsorted(frequency, 1e9)))
    size = np.abs(s[:low]).mean(axis=0)
    through = (size[1, 0] + size[3, 2], size[2, 0] + size[3, 1], size[3, 0] + size[2, 1])
    return PORT_PAIRS[int(np.argmax(through))]


def check_s21(frequency_hz, *curves, port_pairs=None, reflections=(), reference_ohm=None):
    """Return S21Data, or raise ValueError if the values cannot describe a passive channel."""
    frequency = np.asarray(frequency_hz, dtype=float)
    curves = tuple(np.asarray(curve, dtype=complex) for curve in curves)
    reflections = tuple(tuple(np.asarray(curve, dtype=complex) for curve in ends) for ends in reflections)
    if not MIN_POINTS <= frequency.size <= MAX_POINTS:
        raise ValueError(f"The file has {frequency.size} frequency points. It needs {MIN_POINTS} to {MAX_POINTS}.")
    if not all(np.all(np.isfinite(values)) for values in (frequency, curves, reflections)):
        raise ValueError("The file contains a value that is not finite.")
    if frequency[0] < 0 or np.any(np.diff(frequency) <= 0):
        raise ValueError("The frequencies must be 0 or more and must increase from line to line.")
    data = S21Data(frequency, curves, port_pairs, reflections, reference_ohm)
    kind = "SDD" if port_pairs else "S"
    sizes = [(f"{kind}21", np.max(np.abs(curves), axis=0))]
    sizes += [(f"{kind}{end}{end}", np.abs(curve)) for ends in reflections for end, curve in enumerate(ends, 1)]
    for name, size in sizes:
        if size.max() > MAX_GAIN:
            where = frequency[size.argmax()] / 1e9
            raise ValueError(
                f"{name} is {size.max():.3g} at {where:.4g} GHz, which is more than 1. A passive channel cannot amplify. "
                "Check the format (DB, MA or RI) in the file's # line."
            )
    if np.abs(data.s21).max() < 1e-6:
        if port_pairs:
            raise ValueError(f"No signal passes with the port pairs {port_pairs}.")
        raise ValueError("S21 is zero. Check that the signal goes from port 1 to port 2.")
    return data


def _parse(lines, ports):
    """
    Return the frequency unit, number format, reference resistance, number of ports, two-port order, and one row for
    each frequency.

    ports is the number in the file extension. A version 2 file states it again.
    """
    option = None
    version = 1
    order = "21_12"
    seen = {}
    rows, pending = [], []
    reading = True
    in_information = False
    keyword = "reference"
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
                seen[name], keyword = [value], name
                if name == "version":
                    version = 2
                elif name == "network data":
                    ports, order, reference = _check_keywords(seen)
                    if reference is not None:
                        # It replaces the resistance of the option line.
                        option = option and (*option[:2], reference)
            continue
        if in_information:
            continue
        cells = line.split()
        if version == 2 and "network data" not in seen:
            # The values of a keyword, above all the resistances of [Reference], may continue on the next lines.
            seen.setdefault(keyword, []).append(line)
            continue
        if option is None:
            raise ValueError(f'Line {number} comes before the option line, which starts with "#".')
        try:
            values = [float(cell) for cell in cells]
        except ValueError:
            raise ValueError(f"Line {number} is not numeric: {line[:60]}") from None

        # The frequency and one pair for each S-parameter.
        size = 1 + 2 * ports ** 2
        if version == 2:
            pending += values
            while len(pending) >= size:
                rows.append(pending[:size])
                pending = pending[size:]
            continue
        if ports == 4:
            # Only the first line of a frequency point has an odd count, because it starts with the frequency.
            if len(values) % 2 == bool(pending) or len(pending) + len(values) > size:
                raise ValueError(
                    f"Line {number} has {len(values)} numbers. A four-port file has 9, 8, 8 and 8 "
                    "on the four lines of each frequency."
                )
            pending += values
            if len(pending) == size:
                rows.append(pending)
                pending = []
            continue
        if not reading:
            continue
        if len(values) == 5 and rows and values[0] <= rows[-1][0]:
            reading = False  # Noise parameters follow the network data.
            continue
        if len(values) != size:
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
    return (*option, ports, order, rows)


def _parse_option_line(line):
    unit, kind, form, resistance = "GHZ", "S", "MA", 50.0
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
            resistance = _check_resistances(resistances)
        else:
            raise ValueError(f"The option line contains {cell[:20]!r}, which is not known: {line[:60]}")
    if kind != "S":
        raise ValueError(f"The file contains {kind}-parameters. Only S-parameters are supported.")
    return UNITS[unit], form, resistance


def _check_resistances(cells):
    """Return the resistance that all ports have, or raise ValueError."""
    try:
        values = [float(cell) for cell in cells]
    except ValueError:
        values = []
    if not values or not all(0 < value < np.inf for value in values):
        raise ValueError("The reference resistance must be a positive number.")
    if len(set(values)) > 1:
        raise ValueError("The ports have different reference resistances, which is not supported.")
    return values[0]


def _check_keywords(seen):
    """Check the keywords of a version 2 file and return its number of ports, two-port order, and [Reference] or None."""
    def text(name, default):
        return " ".join(seen.get(name, [default])).strip()

    ports = text("number of ports", "")
    if ports not in ("2", "4"):
        raise ValueError("Only two-port and four-port files are supported.")
    if text("matrix format", "Full").lower() != "full":
        raise ValueError("Only [Matrix Format] Full is supported.")
    if "mixed-mode order" in seen:
        raise ValueError("Mixed-mode files are not supported.")
    reference = _check_resistances(text("reference", "").split()) if "reference" in seen else None
    order = text("two-port data order", "")
    if ports == "4":
        return 4, None, reference
    if order not in ("21_12", "12_21"):
        raise ValueError("[Two-Port Data Order] must be 21_12 or 12_21.")
    return 2, order, reference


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
    if not np.any(spectrum):
        raise ValueError("No signal passes at the frequencies that this data rate uses.")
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


def transmission_delay(frequency, s21):
    """Return the average delay of a transmission in seconds."""
    steps = np.diff(frequency)
    if _is_uniform(steps):
        step = float((frequency[-1] - frequency[0]) / steps.size)
        return float(-np.angle(np.sum(s21[1:] * np.conj(s21[:-1]))) / (2 * np.pi * step))
    turns = np.angle(s21[1:] * np.conj(s21[:-1]))
    weights = np.abs(s21[1:] * s21[:-1])
    return float(-np.sum(weights * turns) / (2 * np.pi * np.sum(weights * steps)))


def _is_uniform(steps):
    step = np.median(steps)
    return bool(np.all(np.abs(steps - step) < 0.01 * step))


def _uniform_spectrum(frequency, s21):
    """Return S21 on the grid 0, step, 2 * step, ... and its step."""
    steps = np.diff(frequency)
    step = float(np.median(steps))
    turns = np.angle(s21[1:] * np.conj(s21[:-1]))
    weights = np.abs(s21[1:] * s21[:-1])
    is_uniform = _is_uniform(steps)
    multiples = frequency[0] / step
    on_grid = is_uniform and abs(multiples - round(multiples)) < 0.01 and round(multiples) <= 1
    if not on_grid and not np.any(weights):
        raise ValueError("The signal passes only at single frequencies, so the response between them is unknown.")
    if is_uniform:
        # The average step is less sensitive to rounded frequencies.
        step = float((frequency[-1] - frequency[0]) / steps.size)
    delay = transmission_delay(frequency, s21)
    if not on_grid and np.average(np.abs(turns), weights=weights) > 2.0:
        raise ValueError(f"The frequency step of {steps.max() / 1e6:.4g} MHz is too large for this channel's delay.")

    # Without its delay S21 changes slowly, so it can be interpolated.
    return resample(frequency, s21, delay, extrapolate_transmission(frequency, s21, delay), step)


def resample(frequency, values, delay, start, step):
    """
    Return the grid step and the values on the grid 0, step, 2 * step, ...

    start is the value at 0 Hz. The values must change slowly once the delay is taken out of them.
    """
    size = min(int(round(frequency[-1] / step)), 2 * MAX_POINTS)
    step = frequency[-1] / size
    return step, interpolate(frequency, values, delay, start, np.arange(size + 1) * step)


def interpolate(frequency, values, delay, start, grid):
    """Return the values at the frequencies of grid, which end where the data ends. See resample()."""
    slow = values * np.exp(2j * np.pi * frequency * delay)
    if frequency[0] > 0:
        frequency = np.concatenate([[0.0], frequency])
        slow = np.concatenate([[start], slow])
    else:
        slow = np.concatenate([[start], slow[1:]])
    return _interpolate(grid, frequency, slow) * np.exp(-2j * np.pi * grid * delay)


def extrapolate_transmission(frequency, s21, delay):
    """
    Return the real value of a transmission at 0 Hz.

    The loss is continued as a line over the square root of frequency, which suits conductor loss.
    """
    slow = s21 * np.exp(2j * np.pi * frequency * delay)
    if frequency[0] == 0:
        return slow[0].real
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
