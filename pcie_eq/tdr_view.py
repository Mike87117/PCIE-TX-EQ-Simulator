"""What the window of the impedance profile shows, without the drawing. The desktop program and the web page both use it."""

import numpy as np

from pcie_eq.channel_models import CASCADE
from pcie_eq.tdr import calculate_tdr

__all__ = [
    "RISE_TIMES_PS", "RISE_TIP", "describe_tdr", "describe_reflection", "impedance_range", "reflection_range",
    "reflection_sizes", "take_tdr",
]

_FASTEST = "Fastest"
RISE_TIMES_PS = (_FASTEST, "10", "20", "35", "50", "100", "200")
RISE_TIP = (
    "How fast the test edge rises from 20% to 80%. A faster edge shows shorter parts of the channel.\n"
    "Fastest: as fast as the highest frequency in the file allows. A faster choice than that is not used."
)
_LOWEST_DB = -60.0


def take_tdr(data, chosen):
    """Return (Tdr, "") for one of RISE_TIMES_PS, or None with the reason. data is an S21Data or None."""
    if data is None:
        return None, (
            "The channel has no reflections to show. In the main window, choose S-parameters (.s2p, .s4p) as the "
            "Channel Model and load a file, or choose Cascaded Parts."
        )
    if data.reflection is None:
        return None, (
            "The settings file is from an older version, which did not save the reflections. Load the S-parameter "
            "file again."
        )
    try:
        return calculate_tdr(data, 0.0 if chosen == _FASTEST else float(chosen) * 1e-12), ""
    except ValueError as error:
        return None, str(error)


def impedance_range(result, reference_ohm):
    """Return the ends of the axis. They are at least 15% around the reference, so that a good channel does not look bad."""
    both = np.concatenate([result.near_ohm, result.far_ohm])
    margin = 0.05 * (both.max() - both.min())
    return min(both.min() - margin, 0.85 * reference_ohm), max(both.max() + margin, 1.15 * reference_ohm)


def reflection_sizes(data):
    """Return the reflection at the input and at the output in dB."""
    return [20 * np.log10(np.maximum(np.abs(curve), 1e-9)) for curve in data.reflection]


def reflection_range(sizes):
    return max(_LOWEST_DB, min(-30.0, *(size.min() for size in sizes))), 3.0


def describe_reflection(data, sizes, nyquist):
    used = data.frequency_hz <= nyquist
    largest = [f"{size[used].max():.1f} dB from the {end}" for size, end in zip(sizes, ("input", "output"))]
    return f"Largest reflection up to Nyquist ({nyquist / 1e9:g} GHz): {', '.join(largest)}"


def describe_tdr(data, name, result, chosen):
    """Return the lines about the file and the impedance. result can be None."""
    shown = name if len(name) <= 40 else name[:37] + "..."
    kind = f"SDD11 and SDD22, ports {data.port_pairs}" if data.port_pairs else "S11 and S22"
    if name == CASCADE:
        kind = "SDD11 and SDD22"
    lines = [f"{shown}: {kind}, reference {data.reference_ohm:g} Ω"]
    if result is not None:
        low, high = result.extremes()
        is_limited = chosen != _FASTEST and result.rise_time_s > 1.001e-12 * float(chosen)
        limit = ", the fastest for this file" if is_limited else ""
        lines += [
            f"Channel delay: {result.delay_s * 1e12:.0f} ps one way   Rise time: {result.rise_time_s * 1e12:.1f} ps{limit}",
            f"Lowest impedance: {low[0]:.1f} Ω at {low[1] * 1e12:.0f} ps   "
            f"Highest: {high[0]:.1f} Ω at {high[1] * 1e12:.0f} ps",
        ]
    return lines
