"""
Results in mV and ps instead of parts of the full level and of a UI, and the smallest eye that is allowed.

The simulation always uses a full transmitter level of 1. Only what is shown is converted, so no result depends on
these settings. docs/EYE_LIMITS.md has the conversion and the sources of the limits.
"""

from dataclasses import dataclass
from math import copysign

from pcie_eq.channel_models import ALL_RATES, PAM4_RATES
from pcie_eq.statistical_eye import DEFAULT_TARGET

__all__ = [
    "DEFAULT_LIMITS", "DEFAULT_SWING_MV", "MAX_HEIGHT_MV", "MAX_WIDTH_UI", "NO_LIMIT", "RATES", "SWING_LIMITS_MV",
    "UNIT_NAMES", "EyeUnits",
]

RATES = ALL_RATES
# Of the choice between relative and physical units.
UNIT_NAMES = ("Relative (full level = 1)", "mV and ps")
DEFAULT_SWING_MV = 800.0
SWING_LIMITS_MV = 200.0, 2000.0
MAX_HEIGHT_MV, MAX_WIDTH_UI = 1000.0, 1.0
# Height in mV and width in UI. No public values were found for the other data rates.
DEFAULT_LIMITS = {"16 GT/s": (15.0, 0.3), "32 GT/s": (15.0, 0.3), "64 GT/s": (6.0, 0.1)}
NO_LIMIT = (0.0, 0.0)


def _number(value, digits):
    # Half a step is rounded away from zero: 3.125 ps is 3.13. Adding 0.0 turns -0.0 into 0.0.
    return f"{round(float(value) + copysign(1e-9, value), digits) + 0.0:.{digits}f}"


@dataclass(frozen=True)
class EyeUnits:
    """How to show an eye at one data rate, and its limits. A limit of 0 is none."""
    rate: str
    is_physical: bool
    swing_mv: float
    limit_mv: float = 0.0
    limit_ui: float = 0.0

    # ---------- Conversion ----------

    @property
    def level_mv(self):
        """The full level of 1. The swing goes from -1 to 1."""
        return self.swing_mv / 2

    @property
    def ui_ps(self):
        return 1e12 / RATES[self.rate]

    @property
    def voltage_scale(self):
        return self.level_mv if self.is_physical else 1.0

    @property
    def time_scale(self):
        return self.ui_ps if self.is_physical else 1.0

    @property
    def voltage_digits(self):
        return 1 if self.is_physical else 4

    @property
    def time_digits(self):
        return 2 if self.is_physical else 3

    # ---------- Texts ----------

    @property
    def voltage_unit(self):
        return " (mV)" if self.is_physical else ""

    @property
    def time_unit(self):
        return " (ps)" if self.is_physical else " (UI)"

    def voltage_cell(self, level):
        """A voltage without its unit, for a table that names it in the header."""
        return _number(level * self.voltage_scale, self.voltage_digits)

    def time_cell(self, ui):
        return _number(ui * self.time_scale, self.time_digits)

    def voltage(self, level):
        return self.voltage_cell(level) + (" mV" if self.is_physical else "")

    def time(self, ui):
        return f"{self.time_cell(ui)} ps ({_number(ui, 3)} UI)" if self.is_physical else f"{_number(ui, 3)} UI"

    def short_time(self, ui):
        """A time in only one unit, for a sentence."""
        return self.time_cell(ui) + (" ps" if self.is_physical else " UI")

    def opening_cells(self, opening):
        """Return the height and the width of a statistical eye."""
        if opening.height <= 0.0:
            return "closed", "closed"
        return self.voltage_cell(opening.height), self.time_cell(opening.width_ui)

    # ---------- Limits ----------

    @property
    def target(self):
        """The error rate that the limits belong to."""
        return DEFAULT_TARGET["PAM4" if self.rate in PAM4_RATES else "NRZ"]

    @property
    def has_limits(self):
        return self.limit_mv > 0.0 or self.limit_ui > 0.0

    @property
    def limit_level(self):
        return self.limit_mv / self.level_mv

    def is_checked(self, target):
        return self.has_limits and target == self.target

    def passes(self, opening):
        return opening.height > 0.0 and opening.height >= self.limit_level and opening.width_ui >= self.limit_ui

    def is_below_limits(self, opening, target):
        return self.is_checked(target) and not self.passes(opening)

    def describe_limits(self):
        parts = []
        if self.limit_mv > 0.0:
            parts.append(f"height {self.voltage(self.limit_level)}")
        if self.limit_ui > 0.0:
            parts.append(f"width {self.time(self.limit_ui)}")
        return f"Limits at {self.rate}: {', '.join(parts)}"

    def verdict(self, opening, target):
        """Return one line that compares an eye with the limits, or "" if there are none."""
        if not self.has_limits:
            return ""
        if target != self.target:
            return f"The limits at {self.rate} are for an error rate of {self.target:.0e}, so they are not checked here."
        if opening.height <= 0.0:
            return f"{self.describe_limits()}. Not passed, because the eye is closed."
        margins = []
        if self.limit_mv > 0.0:
            margins.append(("height", opening.height - self.limit_level, self.voltage))
        if self.limit_ui > 0.0:
            margins.append(("width", opening.width_ui - self.limit_ui, self.time))
        if self.passes(opening):
            spare = " and ".join(f"{show(margin)} of {name}" for name, margin, show in margins)
            return f"{self.describe_limits()}. Passed, with {spare} to spare."
        missing = " and ".join(f"{show(-margin)} of {name}" for name, margin, show in margins if margin < 0.0)
        return f"{self.describe_limits()}. Not passed, {missing} missing."
