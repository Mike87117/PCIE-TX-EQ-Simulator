"""The unit, the transmitter swing and the eye limits of a main window. pcie_eq.eye_units has the conversion."""

from dataclasses import dataclass

from PyQt5.QtWidgets import QDialog

from pcie_eq import eye_units
from pcie_eq.eye_units import (
    DEFAULT_LIMITS, DEFAULT_SWING_MV, MAX_HEIGHT_MV, MAX_WIDTH_UI, NO_LIMIT, RATES, SWING_LIMITS_MV,
)
from pcie_eq.gui.help_language import preferences
from pcie_eq.settings_format import stored_limits, units_settings

__all__ = [
    "DEFAULT_LIMITS", "DEFAULT_SWING_MV", "MAX_HEIGHT_MV", "MAX_WIDTH_UI", "NO_LIMIT", "RATES", "SWING_LIMITS_MV",
    "EyeUnits", "Units",
]

_PREFERENCE, _RELATIVE, _PHYSICAL = "units", "relative", "mV and ps"


@dataclass(frozen=True)
class EyeUnits(eye_units.EyeUnits):
    """Also numbers the axes of a plot."""

    def show_on(self, plot, time_label=None):
        """Number the voltage axis of a plot in this unit, and with time_label also the time axis."""
        axes = [("left", "Voltage" + self.voltage_unit, self.voltage_scale)]
        if time_label is not None:
            axes.append(("bottom", time_label + self.time_unit, self.time_scale))
        for side, label, scale in axes:
            axis = plot.getAxis(side)
            if axis.scale != scale or axis.labelText != label:
                axis.setScale(scale)
                plot.setLabel(side, label)


class Units:
    """
    The unit, the transmitter swing and the limits of a main window.

    The swing and the limits are settings: they are saved in files and can be undone. The unit only changes how
    results are shown, and is kept for the next start instead.
    """

    def __init__(self, window):
        self._window = window
        self.is_physical = preferences().value(_PREFERENCE, _PHYSICAL if window.starts_with_mv else _RELATIVE) == _PHYSICAL
        self.restore_defaults()

    def restore_defaults(self):
        self.swing_mv = DEFAULT_SWING_MV
        self.limits = {rate: DEFAULT_LIMITS.get(rate, NO_LIMIT) for rate in RATES}

    def at(self, rate):
        return EyeUnits(rate, self.is_physical, self.swing_mv, *self.limits[rate])

    def for_tab(self, is_pam4):
        """At the data rate that is selected in a tab."""
        return self.at((self._window.pam4_channel_menu if is_pam4 else self._window.channel_menu).rate)

    def use_physical(self, is_physical):
        """Show mV and ps, or relative values, now and after the next start."""
        self.is_physical = is_physical
        preferences().setValue(_PREFERENCE, _PHYSICAL if is_physical else _RELATIVE)

    # ---------- Settings ----------

    def settings(self):
        """Return the settings as JSON-ready values."""
        return units_settings(self.swing_mv, self.limits)

    def restore(self, settings):
        self.swing_mv = settings["tx_swing_mv"]
        self.limits = stored_limits(settings)

    # ---------- Drawing ----------

    def redraw(self):
        """Show every result with the present unit and limits. Nothing is calculated again for this."""
        self._window.full_refresh()
        self._window.pam4_full_refresh()
        self.redraw_windows()

    def redraw_windows(self):
        for dialog in self._window.findChildren(QDialog):
            if hasattr(dialog, "on_units_changed"):
                dialog.on_units_changed()
