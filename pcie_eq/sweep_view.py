"""Texts of the window of a parameter sweep. The desktop program and the web page both use it."""

import numpy as np

from pcie_eq.sweep import ALPHA, CROSSTALK, CTLE, DCD, DJ, JITTER, LINE_LOSS, NOISE

__all__ = ["AUTO_CTLE_TIP", "AUTO_TIPS", "MISSING", "SETTING_TIP", "SWEEP_NAMES", "SweepView", "sweep_stage"]

SWEEP_NAMES = {
    CTLE: "CTLE", ALPHA: "Low-pass Alpha", LINE_LOSS: "Line Loss", NOISE: "Noise", JITTER: "Jitter",
    DJ: "DJ", DCD: "DCD", CROSSTALK: "Crosstalk Strength",
}
_AXES = {
    ALPHA: "Low-pass Alpha (smaller means more loss)", NOISE: "Noise (RMS)", JITTER: "Jitter (UI RMS)",
    DJ: "DJ (UI p-p)", DCD: "DCD (UI p-p)",
    CROSSTALK: "Crosstalk Strength",
}
MISSING = {
    ALPHA: "The selected channel model does not use Low-pass Alpha.",
    LINE_LOSS: "The channel is not a lossy line. Choose a channel model with Lossy Line in the main window.",
    CROSSTALK: "Crosstalk is off. Choose Far-end or Near-end in the main window, with a strength above 0.",
}
SETTING_TIP = "The setting that gets many values. All others stay as they are in the main window."
# The name and the explanation of the first box, by whether it is for PAM4.
AUTO_TIPS = {
    False: ("Auto Phase and DFE Taps", (
        "On: every value gets its own Auto sampling phase, and its own Auto DFE taps if the eye is measured\n"
        "after the DFE. The receiver adapts, as a real one does.\n"
        "Off: every value uses the phase and the taps of the main window."
    )),
    True: ("Auto DFE Taps", (
        "On: every value gets its own Auto DFE taps, if the eye is measured after the DFE.\n"
        "The sampling phase is always chosen automatically.\n"
        "Off: every value uses the taps of the main window."
    )),
}
AUTO_CTLE_TIP = (
    "On: every value gets its own CTLE setting, the one with the largest statistical eye height at the\n"
    "target error rate. The eye is then measured after the CTLE or the DFE. This takes longer.\n"
    "Off: every value uses the CTLE setting of the main window."
)


def sweep_stage(setting, stage, is_auto_ctle):
    """Return the stage to measure at. Before the CTLE, all its settings would be equal."""
    return "CTLE" if stage == "Channel" and (setting == CTLE or is_auto_ctle) else stage


class SweepView:
    """The texts of a Sweep of a setting, in these units."""

    def __init__(self, setting, sweep, units):
        self._setting, self._sweep, self._units = setting, sweep, units

    def axis(self, line_rate):
        """Return the label. line_rate is the data rate that the loss of the line belongs to."""
        if self._setting == LINE_LOSS:
            return f"Line Loss at the Nyquist Frequency of {line_rate} (dB)"
        if self._setting != CTLE:
            return _AXES[self._setting]
        return "CTLE Boost" if self._is_boost else "CTLE Adc (dB)"

    @property
    def _is_boost(self):
        return self._sweep.configs[0].reference_ctle is None

    @property
    def values(self):
        return self._sweep.values

    def format(self, value):
        if self._setting == CTLE:
            return self._format_ctle(value)
        return f"{value:.1f} dB" if self._setting == LINE_LOSS else f"{value:.3f}"

    def _format_ctle(self, value):
        return f"{value:.3f}" if self._is_boost else f"{value:.0f} dB"

    def describe(self, points, current, stage, target, target_text):
        """Return the lines below the plots. points are the SweepPoint of each value, and current is the present value."""
        sweep, openings, chosen = self._sweep, [point.opening for point in points], [point.ctle for point in points]
        lines = [f"Measured after: {stage}, at an error rate of {target_text}"]
        heights = np.array([opening.height for opening in openings])
        best = int(np.argmax(heights))
        if heights[best] > 0.0:
            lines.append(
                f"Largest height: {self._units.voltage(heights[best])} at {self.format(sweep.values[best])}, "
                f"with a width of {self._units.time(openings[best].width_ui)}"
            )
        else:
            lines.append("The eye is closed at every value.")
        for index in np.flatnonzero(np.diff(heights > 0.0)):
            verb = "closes" if heights[index] > 0.0 else "opens"
            first, second = (self.format(sweep.values[index + step]) for step in (0, 1))
            lines.append(f"The eye {verb} between {first} and {second}.")
        lines += self._describe_limits(openings, heights, target)
        used = [setting for setting, height in zip(chosen, heights) if setting is not None and height > 0.0]
        if used:
            name = "boost" if self._is_boost else "Adc"
            lowest, highest = (self._format_ctle(limit(used)) for limit in (min, max))
            settings = highest if lowest == highest else f"{lowest} to {highest}"
            lines.append(f"Auto CTLE: {name} {settings} where the eye is open. Point at a value to see its setting.")
        if current is None:
            return [*lines, "Current value: off"]
        is_outside = not sweep.values[0] <= current <= sweep.values[-1]
        lines.append(f"Current value: {self.format(current)}" + (", outside the plot" if is_outside else ""))
        return lines

    def _describe_limits(self, openings, heights, target):
        """Tell where the eye is large enough. The eye is open at one value at least, if this returns something."""
        if not self._units.is_checked(target) or not np.any(heights > 0.0):
            return []
        passed = np.array([self._units.passes(opening) for opening in openings])
        if passed.all() or not passed.any():
            return [f"{self._units.describe_limits()}. The eye {'passes' if passed.all() else 'is below them'} at every value."]
        lines = [f"{self._units.describe_limits()}."]
        for index in np.flatnonzero(np.diff(passed)):
            verb = "falls below" if passed[index] else "reaches"
            first, second = (self.format(self._sweep.values[index + step]) for step in (0, 1))
            lines.append(f"The eye {verb} the limits between {first} and {second}.")
        return lines

    def point_tip(self, value, size, ctle, is_width=False):
        """Return the text of a point. ctle is the automatic CTLE setting there, or None."""
        text = f"{self.format(value)}: {(self._units.time if is_width else self._units.voltage)(size)}"
        if ctle is None:
            return text
        return f"{text}\nCTLE {'Boost' if self._is_boost else 'Adc'}: {self._format_ctle(ctle)}"
