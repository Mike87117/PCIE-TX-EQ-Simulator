"""What the window of the PAM4 error bursts shows, without the drawing. The desktop program and the web page both use it."""

import numpy as np

from pcie_eq.result_texts import format_rate

__all__ = [
    "BURST_AXIS", "BURST_HEADERS", "BURST_PLOTS", "COUNTS", "COUNT_TIP", "FEW_BURSTS", "RECEIVERS", "at_least", "burst_range",
    "burst_rows", "describe_bursts",
]

COUNTS = {"1 million": 10 ** 6, "10 million": 10 ** 7, "100 million": 10 ** 8}
COUNT_TIP = "More symbols show rarer errors, but take longer.\nThe simulation ends sooner when it has seen many errors."
# Attribute of the result, name, color, whether the line is dashed, and explanation.
RECEIVERS = (
    ("ideal", "Correct feedback", (170, 170, 170), True, (
        "As if the DFE always knew the sent symbols. The statistical eye assumes this too."
    )),
    ("plain", "Real feedback", (255, 165, 0), False, (
        "The DFE feeds back its own decisions. A wrong one disturbs the next symbols."
    )),
    ("precoded", "Real feedback, precoding", (80, 170, 255), False, (
        "The transmitter sends each symbol minus the one it sent before, and the receiver adds them again.\n"
        "Errors that alternate between too high and too low cancel, but the end of a burst becomes a new error."
    )),
)
BURST_HEADERS = ("Receiver", "Symbol Error Rate", "Bit Error Rate", "Bursts", "Errors per Burst", "Longest (Symbols)")
# Title, label of the time axis, and attribute of the Bursts.
BURST_PLOTS = (
    ("Wrong Symbols per Burst", "Wrong Symbols", "sizes"),
    ("Burst Length", "Symbols from the First to the Last Error", "lengths"),
)
BURST_AXIS = "At Least This Many, per Symbol (power of 10)"
FEW_BURSTS = 100


def at_least(values, symbols):
    """Return (x, log10 of the bursts with at least x, for each symbol)."""
    if values.size == 0:
        return np.array([]), np.array([])
    counts = np.cumsum(np.bincount(values)[::-1])[::-1][1:]
    return np.arange(1, counts.size + 1), np.log10(counts / symbols)


def burst_range(result, name):
    """Return the ends of both axes of the plot of an attribute of the Bursts."""
    found = (getattr(result, attribute) for attribute, *_ in RECEIVERS)
    longest = max((int(getattr(bursts, name).max()) for bursts in found if bursts.symbol_errors), default=1)
    return (0.5, max(longest, 5) + 0.5), (np.log10(0.5 / result.symbols), 0.0)


def burst_rows(result):
    """Return the texts of the table without the names. result can be None."""
    if result is None:
        return [[""] * (len(BURST_HEADERS) - 1)] * len(RECEIVERS)
    return [_row(getattr(result, attribute), result.symbols) for attribute, *_ in RECEIVERS]


def _row(bursts, symbols):
    if bursts.symbol_errors == 0:
        return ["none", "none", "0", "", ""]
    return [
        f"{bursts.symbol_errors / symbols:.2e}", f"{bursts.bit_errors / (2 * symbols):.2e}",
        f"{bursts.sizes.size:,}", f"{bursts.sizes.mean():.2f}", f"{bursts.lengths.max()}",
    ]


def describe_bursts(result, count):
    """Return the lines below the plots. count is the wanted number of symbols."""
    lines = [f"{result.symbols:,} symbols simulated."]
    if result.symbols < count:
        lines[0] += " This is enough here, because there were many errors."
    bursts = result.plain.sizes.size
    if bursts < FEW_BURSTS:
        seen = "No wrong decision was seen" if bursts == 0 else f"With only {bursts} bursts, these values are rough"
        lines.append(
            f"{seen}. Calculated symbol error rate with correct feedback, from the statistical eye: "
            f"{format_rate(result.calculated_rate)}."
        )
    if bursts:
        plain, precoded = (
            errors.symbol_errors / result.ideal.symbol_errors for errors in (result.plain, result.precoded)
        )
        lines.append(
            f"Symbol errors compared with correct feedback: {plain:.2f} times with real feedback, "
            f"{precoded:.2f} times with precoding."
        )
    return lines
