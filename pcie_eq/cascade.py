"""
A channel made of several parts behind each other, such as packages, boards and connectors.

Each part is a line with pad capacitances, or an S-parameter file. The parts are joined with their reflections.
See docs/CASCADED_PARTS.md for the formulas, the examples and their sources, and the limits.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.lossy_line import line_gain, loss_at_ratio
from pcie_eq.tdr import MAX_START, MIN_PERIOD, extrapolate_reflection
from pcie_eq.touchstone import (
    MAX_POINTS, S21Data, check_s21, extrapolate_transmission, interpolate, s21_to_impulse, transmission_delay,
)

__all__ = [
    "CAPACITANCE_LIMITS_FF", "Cascade", "DELAY_LIMITS_PS", "EXAMPLES", "FILE_FIELDS", "FREQUENCY_LIMITS_GHZ",
    "LOSS_LIMITS_DB", "MAX_NAME", "MAX_PARTS", "OHM_LIMITS", "PART_FIELDS", "Part", "calculate_cascade", "cascade_channel",
    "clean_name", "describe_loss", "loss_frequency", "part_ends", "part_loss", "use_file",
]

MAX_PARTS = 8
LOSS_LIMITS_DB = (0.0, 40.0)
OHM_LIMITS = (20.0, 200.0)
DELAY_LIMITS_PS = (0.0, 10_000.0)
CAPACITANCE_LIMITS_FF = (0.0, 1000.0)
FREQUENCY_LIMITS_GHZ = (1.0, 64.0)
MAX_NAME = 40
# Heading, field of Part and limits of the numbers of a part.
PART_FIELDS = (
    ("Loss (dB)", "loss_db", LOSS_LIMITS_DB),
    ("Impedance (Ω)", "impedance_ohm", OHM_LIMITS),
    ("Delay (ps)", "delay_ps", DELAY_LIMITS_PS),
    ("C In (fF)", "c_in_ff", CAPACITANCE_LIMITS_FF),
    ("C Out (fF)", "c_out_ff", CAPACITANCE_LIMITS_FF),
)
# A part with an S-parameter file takes these from the file.
FILE_FIELDS = ("loss_db", "impedance_ohm", "delay_ps")
# The highest data rate needs 80 GHz.
_STOP_HZ = 100e9
# One period (1 / step) must hold the way to the far end and back, and the echoes after it.
_STEP_HZ = 10e6
_MAX_DELAY_PS = 20_000.0
# A two-port file with a lower reference resistance than this describes one line of a pair.
_SINGLE_LINE_OHM = 70.0


@dataclass(frozen=True)
class Part:
    """
    A differential line, or an S-parameter file if data is given. A file has its own loss, impedance and delay.

    The impedance is differential. The capacitances are between each line of the pair and ground.
    """
    name: str
    loss_db: float = 0.0
    impedance_ohm: float = 85.0
    delay_ps: float = 0.0
    c_in_ff: float = 0.0
    c_out_ff: float = 0.0
    file_name: str = ""
    data: S21Data | None = None


@dataclass(frozen=True)
class Cascade:
    """The parts from the transmitter to the receiver. The loss of each line belongs to loss_frequency_ghz."""
    parts: tuple[Part, ...]
    loss_frequency_ghz: float
    termination_ohm: float = 85.0


def _example(frequency_ghz, package, board, connector, card):
    return Cascade((
        Part("Root Package", package, 87.5, 180.0, c_in_ff=110.0, c_out_ff=110.0),
        Part("System Board", board, 85.0, 2000.0),
        Part("CEM Connector", connector, 85.0, 60.0),
        Part("Add-in Card", card, 85.0, 700.0, c_out_ff=110.0),
    ), frequency_ghz)


# The largest losses that a link may have, at the Nyquist frequency of each generation.
EXAMPLES = {
    "PCIe 3.0 Budget, 22 dB": _example(4.0, 3.5, 10.3, 1.7, 6.5),
    "PCIe 4.0 Budget, 28 dB": _example(8.0, 5.0, 13.5, 1.5, 8.0),
    "PCIe 5.0 Budget, 36 dB": _example(16.0, 9.0, 16.0, 1.5, 9.5),
}


def use_file(part, file_name, data):
    """Return the part with a loaded S-parameter file, or raise ValueError if the file does not suit."""
    if data.reflection is None:
        raise ValueError("The file has no reflections.")
    ohm = data.reference_ohm
    if data.port_pairs is None and ohm < _SINGLE_LINE_OHM:
        # Two equal lines without coupling have the same S-parameters at twice the resistance.
        ohm *= 2
    # Only the port pairs in use are kept.
    data = S21Data(data.frequency_hz, (data.s21,), None, (data.reflection,), ohm)
    _check_file(file_name, data)
    return Part(part.name, c_in_ff=part.c_in_ff, c_out_ff=part.c_out_ff, file_name=file_name, data=data)


def _check_file(name, data):
    frequency = data.frequency_hz
    step = float(np.diff(frequency).max())
    delay = transmission_delay(frequency, data.s21)
    if not -0.01 <= delay * MIN_PERIOD * step <= 1:
        raise ValueError(f"{name}: the frequency step of {step / 1e6:.4g} MHz is too large for its delay.")
    if 2 * delay * frequency[0] > MAX_START:
        raise ValueError(
            f"{name} starts at {frequency[0] / 1e6:.4g} MHz. Its delay needs "
            f"{MAX_START / (2 * delay) / 1e6:.4g} MHz or less."
        )


# ---------- Networks: (S11, S21, S22). All parts pass the same signal in both directions, so S12 equals S21. ----------

def _join(first, second):
    """Return the network of two networks behind each other, with every echo between them."""
    (a11, a21, a22), (b11, b21, b22) = first, second
    echoes = 1 / (1 - a22 * b11)
    return a11 + a21 ** 2 * b11 * echoes, a21 * b21 * echoes, b22 + b21 ** 2 * a22 * echoes


def _between(network, ohm, outside_ohm):
    """Return a network with the reference resistance ohm for the reference resistance outside_ohm."""
    r = (ohm - outside_ohm) / (ohm + outside_ohm)
    through = np.sqrt(1 - r ** 2)
    return _join(_join((r, through, -r), network), (-r, through, r))


def _pads(capacitance_ff, frequency, ohm):
    """A capacitance from each line to ground. For the differential signal, they are in series."""
    y = 2j * np.pi * frequency * capacitance_ff * 1e-15 / 2 * ohm
    return -y / (2 + y), 2 / (2 + y), -y / (2 + y)


def _network(part, frequency, loss_frequency_hz, ohm):
    if part.data is None:
        gain = line_gain(frequency / loss_frequency_hz, part.loss_db)
        inside, own_ohm = (0.0, gain * np.exp(-2j * np.pi * frequency * part.delay_ps * 1e-12), 0.0), part.impedance_ohm
    else:
        nodes, s21, (s11, s22) = part.data.frequency_hz, part.data.s21, part.data.reflection
        delay = transmission_delay(nodes, s21)
        starts = (
            extrapolate_reflection(nodes, s11), extrapolate_transmission(nodes, s21, delay),
            extrapolate_reflection(nodes, s22),
        )
        inside = tuple(
            interpolate(nodes, curve, delay, start, frequency) for curve, start in zip((s11, s21, s22), starts)
        )
        own_ohm = part.data.reference_ohm
    network = _between(inside, own_ohm, ohm)
    if part.c_in_ff:
        network = _join(_pads(part.c_in_ff, frequency, ohm), network)
    if part.c_out_ff:
        network = _join(network, _pads(part.c_out_ff, frequency, ohm))
    return network


# ---------- Whole channel ----------

# The windows and every redraw ask for the same channels again.
@lru_cache(maxsize=16)
def calculate_cascade(cascade):
    """Return the S21Data of all parts together, or raise ValueError."""
    if not 1 <= len(cascade.parts) <= MAX_PARTS:
        raise ValueError(f"A channel needs 1 to {MAX_PARTS} parts.")
    files = [part.data for part in cascade.parts if part.data is not None]
    if sum(data.frequency_hz.size for data in files) > MAX_POINTS:
        raise ValueError(f"The files of all parts together have more than {MAX_POINTS} frequency points.")
    delay = sum(_delay_ps(part) for part in cascade.parts)
    if delay > _MAX_DELAY_PS:
        raise ValueError(f"The delays of all parts add up to {delay:.0f} ps. At most {_MAX_DELAY_PS:.0f} ps are possible.")
    stop = min([_STOP_HZ, *(data.frequency_hz[-1] for data in files)])
    frequency = np.arange(int(stop / _STEP_HZ + 1e-6) + 1) * _STEP_HZ
    ohm = cascade.termination_ohm
    total = (0.0, 1.0, 0.0)
    for part in cascade.parts:
        total = _join(total, _network(part, frequency, cascade.loss_frequency_ghz * 1e9, ohm))
    s11, s21, s22 = (np.broadcast_to(curve, frequency.shape).astype(complex) for curve in total)
    return check_s21(frequency, s21, reflections=((s11, s22),), reference_ohm=ohm)


@lru_cache(maxsize=32)
def cascade_channel(cascade, symbol_rate_hz, spb=32):
    """Return the channel for the simulation at a symbol rate, or raise ValueError."""
    source = s21_to_impulse(calculate_cascade(cascade), symbol_rate_hz, spb)
    return ChannelConfig(mode="impulse_response", impulse_source=source)


def part_loss(cascade, part, frequency_hz):
    """Return the loss in dB of one part alone at a frequency, without the effects of its ends."""
    if part.data is not None:
        return part.data.loss_db(frequency_hz)
    return float(loss_at_ratio(part.loss_db, frequency_hz / (cascade.loss_frequency_ghz * 1e9)))


def loss_frequency(cascade, nyquist_hz):
    """Return the Nyquist frequency, or the end of the shortest file if this is lower, because nothing is known beyond it."""
    return min(nyquist_hz, *(float(part.data.frequency_hz[-1]) for part in cascade.parts if part.data is not None), np.inf)


def describe_loss(cascade, nyquist_hz):
    """Return the loss of each part alone at loss_frequency(), and a text about the whole channel."""
    end_hz = loss_frequency(cascade, nyquist_hz)
    place = f"at Nyquist ({nyquist_hz / 1e9:g} GHz)"
    if end_hz < nyquist_hz:
        place = f"at {end_hz / 1e9:.4g} GHz, where a file ends before Nyquist ({nyquist_hz / 1e9:g} GHz)"
    nyquist_hz = end_hz
    losses = [part_loss(cascade, part, nyquist_hz) for part in cascade.parts]
    # Rounded first, so that the shown numbers add up.
    total, alone = round(calculate_cascade(cascade).loss_db(nyquist_hz), 1), round(sum(losses), 1)
    largest = max(range(len(losses)), key=losses.__getitem__)
    return losses, (
        f"Whole channel {place}: {total:.1f} dB = {alone:.1f} dB of the parts "
        f"{'-' if total < alone else '+'} {abs(total - alone):.1f} dB from reflections and capacitances\n"
        f"Largest loss: {cascade.parts[largest].name}, {losses[largest]:.1f} dB"
        + (f" ({losses[largest] / alone:.0%} of the parts)" if alone > 0 else "")
    )


def clean_name(text):
    """Return a name for a part, or "" if nothing is left. Reports are HTML, so "<" is replaced."""
    return "".join(c if c.isprintable() and c != "<" else "_" for c in text.strip()[:MAX_NAME])


def _delay_ps(part):
    if part.data is None:
        return part.delay_ps
    return max(0.0, transmission_delay(part.data.frequency_hz, part.data.s21) * 1e12)


def part_ends(cascade):
    """Return where each part ends, as a fraction of the delay of all parts."""
    ends = np.cumsum([_delay_ps(part) for part in cascade.parts])
    return (ends / ends[-1] if ends[-1] > 0 else ends).tolist()
