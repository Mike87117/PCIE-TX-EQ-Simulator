"""Window with the statistical eye height and width for many values of one setting."""

from dataclasses import dataclass
from functools import partial

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.help_language import explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import OPENING_TIP, TARGETS, make_target_combo
from pcie_eq.sweep import (
    ALPHA, CROSSTALK, CTLE, DCD, DJ, JITTER, LINE_LOSS, NOISE, SWEEPS, Sweep, calculate_sweep, make_sweep, sweep_key,
)

__all__ = ["SweepWindow"]

_NAMES = {
    CTLE: "CTLE", ALPHA: "Low-pass Alpha", LINE_LOSS: "Line Loss", NOISE: "Noise", JITTER: "Jitter",
    DJ: "DJ", DCD: "DCD", CROSSTALK: "Crosstalk Strength",
}
_AXES = {
    ALPHA: "Low-pass Alpha (smaller means more loss)", NOISE: "Noise (RMS)", JITTER: "Jitter (UI RMS)",
    DJ: "DJ (UI p-p)", DCD: "DCD (UI p-p)",
    CROSSTALK: "Crosstalk Strength",
}
_MISSING = {
    ALPHA: "The selected channel model does not use Low-pass Alpha.",
    LINE_LOSS: "The channel is not a lossy line. Choose a channel model with Lossy Line in the main window.",
    CROSSTALK: "Crosstalk is off. Choose Far-end or Near-end in the main window, with a strength above 0.",
}
_COLOR, _LIMIT_COLOR = (80, 170, 255), (255, 120, 120)


@dataclass(frozen=True)
class _Inputs:
    """sweep and key are None if the current settings do not use the setting."""
    setting: str
    sweep: Sweep | None
    stage: str
    is_automatic: bool
    is_auto_ctle: bool
    key: tuple | None
    line_rate: str


class SweepWindow(KeyedWindow):
    """
    Follows the settings while it is open. Only the swept setting itself needs no new calculation.

    inputs() returns (simulation config, stage name), and channel_menu() the ChannelMenu of the tab.
    """

    def __init__(self, main_window, title, is_pam4, inputs, channel_menu):
        super().__init__(main_window, title)
        self._is_pam4, self._config, self._channel_menu = is_pam4, inputs, channel_menu

    def _build(self):
        self.setting_combo = QComboBox()
        for setting in SWEEPS:
            self.setting_combo.addItem(_NAMES[setting], setting)
        set_tip(self.setting_combo, "The setting that gets many values. All others stay as they are in the main window.")
        self.setting_combo.currentIndexChanged.connect(self.update_now)
        self.automatic_box = QCheckBox("Auto DFE Taps" if self._is_pam4 else "Auto Phase and DFE Taps")
        self.automatic_box.setChecked(True)
        set_tip(
            self.automatic_box,
            "On: every value gets its own Auto DFE taps, if the eye is measured after the DFE.\n"
            "The sampling phase is always chosen automatically.\n"
            "Off: every value uses the taps of the main window."
            if self._is_pam4 else
            "On: every value gets its own Auto sampling phase, and its own Auto DFE taps if the eye is measured\n"
            "after the DFE. The receiver adapts, as a real one does.\n"
            "Off: every value uses the phase and the taps of the main window."
        )
        self.automatic_box.toggled.connect(self.update_now)
        self.auto_ctle_box = QCheckBox("Auto CTLE")
        set_tip(
            self.auto_ctle_box,
            "On: every value gets its own CTLE setting, the one with the largest statistical eye height at the\n"
            "target error rate. The eye is then measured after the CTLE or the DFE. This takes longer.\n"
            "Off: every value uses the CTLE setting of the main window."
        )
        self.auto_ctle_box.toggled.connect(self.update_now)
        self.target_combo = make_target_combo(self._is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (link_label(QLabel("Setting"), self.setting_combo), self.setting_combo, self.automatic_box,
                       self.auto_ctle_box, link_label(QLabel("Target Error Rate"), self.target_combo), self.target_combo,
                       self.status):
            top.addWidget(widget)
        top.addWidget(self._make_progress(), stretch=1)

        smallest = "Smallest " if self._is_pam4 else ""
        self.plots, self.lines, self.points, self.markers, self.limit_lines = [], [], [], [], []
        for is_width, title in enumerate((f"{smallest}Eye Height", f"{smallest}Eye Width")):
            plot = Plot(title=title)
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            for side in ("left", "bottom"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            self.lines.append(plot.plot(pen=pg.mkPen(_COLOR, width=2)))
            points = pg.ScatterPlotItem(size=8, pen=pg.mkPen(None), brush=pg.mkBrush(_COLOR), hoverable=True,
                                        hoverSize=12, tip=partial(self._point_tip, is_width=bool(is_width)))
            marker = pg.InfiniteLine(
                pen=pg.mkPen((200, 200, 200), style=Qt.DashLine), label="Current",
                labelOpts={"position": 0.95, "color": (200, 200, 200)},
            )
            limit_line = pg.InfiniteLine(
                angle=0, pen=pg.mkPen(_LIMIT_COLOR, style=Qt.DashLine), label="Limit",
                labelOpts={"position": 0.03, "color": _LIMIT_COLOR},
            )
            self.limit_lines.append(limit_line)
            for item in (points, marker, limit_line):
                item.hide()
                plot.addItem(item)
            self.plots.append(plot)
            self.points.append(points)
            self.markers.append(marker)
        self.plots[1].setXLink(self.plots[0])

        self.missing = explanation_label("")
        self.missing.setStyleSheet("font-weight: bold")
        self.missing.hide()
        self.summary = QLabel()
        set_tip(self.summary, OPENING_TIP)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["Parameter Sweep"]))
        layout.addLayout(top)
        layout.addWidget(self.missing)
        for plot in self.plots:
            layout.addWidget(plot, stretch=1)
        layout.addWidget(self.summary)
        resize_within_screen(self, 820, 780, self.parent().screen())

    def _take_inputs(self):
        config, stage = self._config()
        setting, is_automatic = self.setting_combo.currentData(), self.automatic_box.isChecked()
        is_auto_ctle = setting != CTLE and self.auto_ctle_box.isChecked()
        if stage == "Channel" and (setting == CTLE or is_auto_ctle):
            stage = "CTLE"  # Before the CTLE, all its settings would be equal.
        menu = self._channel_menu()
        sweep = make_sweep(setting, config, menu.channel_config, menu.line_loss_db, menu.line_channel)
        key = None if sweep is None else (setting, *sweep_key(sweep, stage, is_automatic, is_auto_ctle))
        return _Inputs(setting, sweep, stage, is_automatic, is_auto_ctle, key, menu.line_rate)

    @staticmethod
    def _calculate(inputs, report):
        if inputs.sweep is None:
            return None
        return calculate_sweep(
            inputs.sweep, inputs.stage, inputs.is_automatic, TARGETS.values(), report, inputs.is_auto_ctle
        )

    # ---------- Drawing ----------

    def _draw(self):
        # The sweep of the CTLE sets it to every value.
        self.auto_ctle_box.setEnabled(self.setting_combo.currentData() != CTLE)
        self._units = units = self.parent().units.for_tab(self._is_pam4)
        target = TARGETS[self.target_combo.currentText()]
        for plot, name, unit, scale, line, limit in zip(
            self.plots, ("Height", "Width"), (units.voltage_unit, units.time_unit), (units.voltage_scale, units.time_scale),
            self.limit_lines, (units.limit_level, units.limit_ui),
        ):
            plot.getAxis("left").setScale(scale)
            plot.setLabel("left", name + unit)
            line.setValue(limit)
            line.setVisible(self.result is not None and limit > 0.0 and units.is_checked(target))
        has_result = self.result is not None
        for item in (*self.lines, *self.points, *self.markers):
            item.setVisible(has_result)
        sweep = None if self.inputs is None else self.inputs.sweep
        is_missing = self.inputs is not None and sweep is None
        set_explanation(self.missing, _MISSING[self.inputs.setting] if is_missing else "")
        self.missing.setVisible(is_missing)
        if not has_result:
            self.summary.clear()
            return
        # While other settings are being calculated, the old result keeps its own value.
        latest = self._take_inputs()
        shown = latest if latest.key == self.inputs.key else self.inputs
        current = shown.sweep.current
        found = self.result[target]
        openings, chosen = [point.opening for point in found], [point.ctle for point in found]
        for plot, line, points, marker, values in zip(
            self.plots, self.lines, self.points, self.markers,
            ([opening.height for opening in openings], [opening.width_ui for opening in openings]),
        ):
            line.setData(sweep.values, values)
            points.setData(sweep.values, values, data=chosen)
            marker.setValue(current)
            plot.setLabel("bottom", self._axis(shown.line_rate))
            plot.setXRange(sweep.values[0], sweep.values[-1], padding=0.02)
            plot.setYRange(0.0, max(*values, 0.1) * 1.1, padding=0)
        self.summary.setText(self._describe(sweep, openings, chosen, current))

    def _axis(self, line_rate):
        if self.inputs.setting == LINE_LOSS:
            return f"Line Loss at the Nyquist Frequency of {line_rate} (dB)"
        if self.inputs.setting != CTLE:
            return _AXES[self.inputs.setting]
        return "CTLE Boost" if self._is_boost() else "CTLE Adc (dB)"

    def _is_boost(self):
        return self.inputs.sweep.configs[0].reference_ctle is None

    def _format(self, value):
        if self.inputs.setting == CTLE:
            return self._format_ctle(value)
        return f"{value:.1f} dB" if self.inputs.setting == LINE_LOSS else f"{value:.3f}"

    def _format_ctle(self, value):
        return f"{value:.3f}" if self._is_boost() else f"{value:.0f} dB"

    def _describe(self, sweep, openings, chosen, current):
        target = self.target_combo.currentText()
        lines = [f"Measured after: {self.inputs.stage}, at an error rate of {target}"]
        heights = np.array([opening.height for opening in openings])
        best = int(np.argmax(heights))
        if heights[best] > 0.0:
            lines.append(
                f"Largest height: {self._units.voltage(heights[best])} at {self._format(sweep.values[best])}, "
                f"with a width of {self._units.time(openings[best].width_ui)}"
            )
        else:
            lines.append("The eye is closed at every value.")
        for index in np.flatnonzero(np.diff(heights > 0.0)):
            verb = "closes" if heights[index] > 0.0 else "opens"
            first, second = (self._format(sweep.values[index + step]) for step in (0, 1))
            lines.append(f"The eye {verb} between {first} and {second}.")
        lines += self._describe_limits(sweep, openings, heights)
        used = [setting for setting, height in zip(chosen, heights) if setting is not None and height > 0.0]
        if used:
            name = "boost" if self._is_boost() else "Adc"
            lowest, highest = (self._format_ctle(limit(used)) for limit in (min, max))
            settings = highest if lowest == highest else f"{lowest} to {highest}"
            lines.append(f"Auto CTLE: {name} {settings} where the eye is open. Point at a value to see its setting.")
        is_outside = not sweep.values[0] <= current <= sweep.values[-1]
        lines.append(f"Current value: {self._format(current)}" + (", outside the plot" if is_outside else ""))
        return "\n".join(lines)

    def _describe_limits(self, sweep, openings, heights):
        """Tell where the eye is large enough. The eye is open at one value at least, if this returns something."""
        if not self._units.is_checked(TARGETS[self.target_combo.currentText()]) or not np.any(heights > 0.0):
            return []
        passed = np.array([self._units.passes(opening) for opening in openings])
        if passed.all() or not passed.any():
            return [f"{self._units.describe_limits()}. The eye {'passes' if passed.all() else 'is below them'} at every value."]
        lines = [f"{self._units.describe_limits()}."]
        for index in np.flatnonzero(np.diff(passed)):
            verb = "falls below" if passed[index] else "reaches"
            first, second = (self._format(sweep.values[index + step]) for step in (0, 1))
            lines.append(f"The eye {verb} the limits between {first} and {second}.")
        return lines

    def _point_tip(self, x, y, data, is_width=False):
        text = f"{self._format(x)}: {(self._units.time if is_width else self._units.voltage)(y)}"
        if data is None:
            return text
        return f"{text}\nCTLE {'Boost' if self._is_boost() else 'Adc'}: {self._format_ctle(data)}"
