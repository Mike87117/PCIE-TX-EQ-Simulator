"""
Impedance along a channel, calculated from the reflections in its S-parameter file (time domain reflectometry).

See docs/TDR.md for the method, its sources and its limits.
"""

from dataclasses import dataclass

import numpy as np

from pcie_eq.touchstone import resample, transmission_delay

__all__ = ["MAX_START", "MIN_PERIOD", "Tdr", "calculate_tdr", "extrapolate_reflection", "fastest_rise_time"]

# A Gaussian edge rises from 20% to 80% within this many standard deviations.
RISE_PER_SIGMA = 1.6832
# The spectrum of the edge falls to 2% at the end of the file, so the missing data hardly matters.
END_ANGLE = 2.8
STEPS_PER_SIGMA = 6
MAX_STEPS = 2 ** 22
# The part of the period that is left for what comes before the first reflection, and how much of the edge has to fit.
LEAD = 0.1
LEAD_SIGMAS = 5
# One period (1 / frequency step) must hold the way to the far end and back, and the echoes after it.
MIN_PERIOD = 2.5
# Largest way to the far end and back in periods of the first frequency. The value at 0 Hz would otherwise be a guess.
MAX_START = 0.15
# Keeps the impedance of an open and a shorted line finite.
MAX_REFLECTION = 0.98


@dataclass(frozen=True, eq=False)
class Tdr:
    """
    Impedance against the position in the channel, which is given as the delay from the input in seconds.

    near_ohm is measured from the input and far_ohm from the output. Each is more accurate near its own end.
    """
    position_s: np.ndarray
    near_ohm: np.ndarray
    far_ohm: np.ndarray
    delay_s: float
    rise_time_s: float

    def extremes(self):
        """
        Return ((ohm, position), (ohm, position)) of the lowest and the highest impedance inside the channel.

        The half next to each end is measured from that end. The edges at both ends are left out, because
        they still belong partly to the reference resistance.
        """
        edge = min(1.5 * self.rise_time_s / RISE_PER_SIGMA, self.delay_s / 4)
        inside = (self.position_s >= edge) & (self.position_s <= self.delay_s - edge)
        if not inside.any():  # A channel that is much shorter than the edge has no position between its ends.
            inside[np.argmin(np.abs(self.position_s - self.delay_s / 2))] = True
        position = self.position_s[inside]
        ohm = np.where(position <= self.delay_s / 2, self.near_ohm[inside], self.far_ohm[inside])
        return tuple((float(ohm[index]), float(position[index])) for index in (ohm.argmin(), ohm.argmax()))


def fastest_rise_time(data):
    """Return the fastest 20% to 80% rise time in seconds that the file's highest frequency allows."""
    return RISE_PER_SIGMA * _fastest_sigma(data.frequency_hz)


def _fastest_sigma(frequency):
    return END_ANGLE / (2 * np.pi * float(frequency[-1]))


def calculate_tdr(data, rise_time_s=0.0):
    """
    Return the Tdr of S21Data that has reflections, or raise ValueError.

    A rise time that is too fast for the file is replaced by the fastest possible one.
    """
    frequency = data.frequency_hz
    step = float(np.median(np.diff(frequency)))
    delay = transmission_delay(frequency, data.s21)
    if abs(delay) * step < 1e-6:
        raise ValueError("The impedance cannot be calculated: the channel has no delay.")
    if not 0 < delay * MIN_PERIOD <= 1 / step:
        raise ValueError(
            f"The impedance cannot be calculated: the frequency step of {step / 1e6:.4g} MHz is too large for this "
            "channel's delay."
        )
    if frequency[0] * 2 * delay > MAX_START:
        raise ValueError(
            f"The impedance cannot be calculated: the file starts at {frequency[0] / 1e6:.4g} MHz. This channel's "
            f"delay needs {MAX_START / (2 * delay) / 1e6:.4g} MHz or less."
        )
    rise_time = max(rise_time_s, fastest_rise_time(data))
    near, far = (_step_reflection(frequency, curve, delay, step, rise_time) for curve in data.reflection)
    margin = max(0.05 * delay, rise_time)
    count = max(400, min(8000, int(np.ceil((delay + 2 * margin) / (rise_time / 10)))))
    position = np.linspace(-margin, delay + margin, count)
    # The signal passes every position on its way there and back.
    return Tdr(
        position, _impedance(near(2 * position), data.reference_ohm),
        _impedance(far(2 * (delay - position)), data.reference_ohm), delay, rise_time,
    )


def _impedance(reflection, reference_ohm):
    reflection = np.clip(reflection, -MAX_REFLECTION, MAX_REFLECTION)
    return reference_ohm * (1 + reflection) / (1 - reflection)


def _step_reflection(frequency, curve, delay, step, rise_time):
    """Return a function that gives the reflected part of an edge, whose middle arrives at time 0."""
    # The reflections come between 0 and twice the delay, so the curve is slowest without the delay in the middle.
    step, spectrum = resample(frequency, curve, delay, extrapolate_reflection(frequency, curve), step)
    sigma = rise_time / RISE_PER_SIGMA
    # A slower edge than this would not fit before the first reflection. Its start would come back at the end of the period.
    first = min(sigma, max(_fastest_sigma(frequency), LEAD / LEAD_SIGMAS / step))
    angular = 2 * np.pi * step * np.arange(spectrum.size)
    spectrum = spectrum * np.exp(-(angular * first) ** 2 / 2)
    count = max(2 * spectrum.size, min(MAX_STEPS, int(np.ceil(STEPS_PER_SIGMA / (step * first)))))
    # The impulse response times its time step.
    impulse = np.fft.irfft(spectrum, count)
    before = round(count * LEAD)
    impulse = np.roll(impulse, before)
    if first < sigma:  # The rest of the edge is added with enough room on both sides.
        rest = np.sqrt(sigma ** 2 - first ** 2) * count * step
        room = int(np.ceil(LEAD_SIGMAS * rest))
        impulse, before = np.pad(impulse, room), before + room
        turn = 2 * np.pi * np.fft.rfftfreq(impulse.size)
        impulse = np.fft.irfft(np.fft.rfft(impulse) * np.exp(-(turn * rest) ** 2 / 2), impulse.size)
    response = np.cumsum(impulse) - impulse / 2
    times = (np.arange(impulse.size) - before) / (count * step)
    return lambda time: np.interp(time, times, response)


def extrapolate_reflection(frequency, curve):
    """Return the real value at 0 Hz of a reflection, whose real part is an even function of frequency."""
    if frequency[0] == 0:
        return float(curve[0].real)
    nodes = np.unique(np.searchsorted(frequency, frequency[0] * np.arange(1, 5) * (1 - 1e-9)).clip(max=frequency.size - 1))
    squares = frequency[nodes] ** 2
    value = 0.0
    for index, node in enumerate(nodes):
        others = np.delete(squares, index)
        value += curve[node].real * np.prod(others / (others - squares[index]))
    return float(np.clip(value, -1.0, 1.0))
