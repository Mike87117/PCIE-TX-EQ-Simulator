"""
NRZ test pattern menu for PCIe TX/RX EQ Simulator.

Maps menu names to PatternConfig requests. "Random" is not listed here because
its bits come from the window's own RNG.
"""

from pcie_eq.gui.constants import BIT_COUNT
from pcie_eq.pattern_config import PatternConfig, generate_pattern

__all__ = ["MENU_PATTERNS", "NRZ_PATTERNS", "RANDOM_PATTERN", "generate_nrz_pattern_bits"]

RANDOM_PATTERN = "Random"

# The eye and DFE plots draw only a subset of the symbols. This index is drawn in
# every view, is inside the waveform plot, and is past the 20-symbol warm-up.
_EVENT_INDEX = 44

# All patterns that a settings file can contain.
NRZ_PATTERNS = {
    **{f"PRBS{order}": {"pattern_type": "nrz_prbs", "prbs_order": order} for order in (7, 9, 15, 23, 31)},
    "Alternating (0101)": {"pattern_type": "nrz_alternating"},
    "Long Run (8 bits)": {"pattern_type": "nrz_long_run", "run_length": 8},
    "Single Bit Pulse": {"pattern_type": "nrz_single_bit_pulse", "pulse_index": _EVENT_INDEX},
    "Single Transition": {"pattern_type": "nrz_single_transition", "transition_index": _EVENT_INDEX},
}

# The eye of a longer PRBS looks like the one of random bits, because BIT_COUNT bits are only a small part of it.
_ONLY_IN_FILES = ("PRBS9", "PRBS15", "PRBS23", "PRBS31")
MENU_PATTERNS = (RANDOM_PATTERN, *(name for name in NRZ_PATTERNS if name not in _ONLY_IN_FILES))


def generate_nrz_pattern_bits(name):
    """Return BIT_COUNT bits for a deterministic menu pattern."""
    return generate_pattern(PatternConfig(count=BIT_COUNT, **NRZ_PATTERNS[name])).values
