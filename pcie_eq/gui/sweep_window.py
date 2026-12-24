"""Window with the statistical eye height and width for many values of one setting."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import NOTE, OPENING_TIP, TARGETS, FollowingWindow, make_target_combo
from pcie_eq.sweep import ALPHA, CROSSTALK, CTLE, JITTER, NOISE, SWEEPS, Sweep, calculate_sweep, make_sweep, sweep_key

__all__ = ["SweepWindow"]

# A sweep needs seconds. It must not keep the other statistical windows waiting, or touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sweep")
_NAMES = {
    CTLE: "CTLE", ALPHA: "Low-pass Alpha", NOISE: "Noise", JITTER: "Jitter", CROSSTALK: "Crosstalk Strength",
}
_AXES = {
    ALPHA: "Low-pass Alpha (smaller means more loss)", NOISE: "Noise (RMS)", JITTER: "Jitter (UI RMS)",
    CROSSTALK: "Crosstalk Strength",
}
_MISSING = {
    ALPHA: "The selected channel model does not use Low-pass Alpha.",
    CROSSTALK: "Crosstalk is off. Choose Far-end or Near-end in the main window, with a strength above 0.",
}
_COLOR = (80, 170, 255)


@dataclass(frozen=True)
class _Inputs:
    """sweep and key are None if the current settings do not use the setting."""
    setting: str
    sweep: Sweep | None
    stage: str
    is_automatic: bool
    key: tuple | None


class SweepWindow(FollowingWindow):
    """
    Follows the settings while it is open. Only the swept setting itself needs no new calculation.

    inputs() returns (simulation config, stage name), and channel_at(alpha) the channel with this alpha.
    """

    def __init__(self, main_window, title, is_pam4, inputs, channel_at):
        super().__init__(main_window, title)
        self._is_pam4, self._config, self._channel_at = is_pam4, inputs, channel_at
        self._background = None

    def _build(self):
        self.setting_combo = QComboBox()
        for setting in SWEEPS:
            self.setting_combo.addItem(_NAMES[setting], setting)
        self.setting_combo.currentIndexChanged.connect(self.update_now)
        self.automatic_box = QCheckBox("Auto DFE Taps" if self._is_pam4 else "Auto Phase and DFE Taps")
        self.automatic_box.setChecked(True)
        self.automatic_box.setToolTip(
            "On: every value gets its own Auto DFE taps, if the eye is measured after the DFE.\n"
            "The sampling phase is always chosen automatically.\n"
            "Off: every value uses the taps of the main window."
            if self._is_pam4 else
            "On: every value gets its own Auto sampling phase, and its own Auto DFE taps if the eye is measured\n"
            "after the DFE. The receiver adapts, as a real one does.\n"
            "Off: every value uses the phase and the taps of the main window."
        )
        self.automatic_box.toggled.connect(self.update_now)
        self.target_combo = make_target_combo(self._is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        # The row must not move when the calculation ends.
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(policy)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (QLabel("Setting"), self.setting_combo, self.automatic_box, QLabel("Target Error Rate"),
                       self.target_combo, self.status):
            top.addWidget(widget)
        top.addWidget(self.progress, stretch=1)

        smallest = "Smallest " if self._is_pam4 else ""
        self.plots, self.lines, self.points, self.markers = [], [], [], []
        for title, axis in ((f"{smallest}Eye Height", "Height"), (f"{smallest}Eye Width", "Width (UI)")):
            plot = pg.PlotWidget(title=title)
            plot.setLabel("left", axis)
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            for side in ("left", "bottom"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            self.lines.append(plot.plot(pen=pg.mkPen(_COLOR, width=2)))
            points = pg.ScatterPlotItem(size=8, pen=pg.mkPen(None), brush=pg.mkBrush(_COLOR), hoverable=True,
                                        hoverSize=12, tip=self._point_tip)
            marker = pg.InfiniteLine(
                pen=pg.mkPen((200, 200, 200), style=Qt.DashLine), label="Current",
                labelOpts={"position": 0.95, "color": (200, 200, 200)},
            )
            for item in (points, marker):
                item.hide()
                plot.addItem(item)
            self.plots.append(plot)
            self.points.append(points)
            self.markers.append(marker)
        self.plots[1].setXLink(self.plots[0])

        self.summary = QLabel()
        self.summary.setToolTip(OPENING_TIP)
        note = QLabel(NOTE)
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        for plot in self.plots:
            layout.addWidget(plot, stretch=1)
        layout.addWidget(self.summary)
        layout.addWidget(note)
        resize_within_screen(self, 820, 780, self.parent().screen())

    def _take_inputs(self):
        config, stage = self._config()
        setting, is_automatic = self.setting_combo.currentData(), self.automatic_box.isChecked()
        if setting == CTLE and stage == "Channel":
            stage = "CTLE"  # Before the CTLE, all values would be equal.
        sweep = make_sweep(setting, config, self._channel_at)
        key = None if sweep is None else (setting, *sweep_key(sweep, stage, is_automatic))
        return _Inputs(setting, sweep, stage, is_automatic, key)

    # ---------- Calculation ----------

    def _start(self, inputs):
        self._background = BackgroundJob(_WORKER, self._calculate, inputs)
        return self._background.future

    @staticmethod
    def _calculate(inputs, report):
        if inputs.sweep is None:
            return None
        return calculate_sweep(inputs.sweep, inputs.stage, inputs.is_automatic, TARGETS.values(), report)

    def _is_result_for(self, inputs):
        return self.result is not None and self.inputs.key == inputs.key

    def schedule_update(self):
        if not self.isVisible():
            return
        inputs = self._take_inputs()
        is_waiting = self._timer.isActive() or self._is_outdated
        if self._job is not None and not is_waiting and self._job_inputs.key == inputs.key:
            return  # This is already being calculated.
        if self._job is None and not is_waiting and self._is_result_for(inputs):
            self._draw()
            return
        super().schedule_update()

    def update_now(self):
        if self._job is None:
            inputs = self._take_inputs()
            if self._is_result_for(inputs):
                self._timer.stop()
                self._draw()
                self._set_status("")
                return
        else:
            self._background.is_stopped = True
        super().update_now()

    def _check_job(self):
        self.progress.setRange(0, self._background.total)
        self.progress.setValue(self._background.done)
        super()._check_job()

    def _set_status(self, text):
        super()._set_status(text)
        self.progress.setVisible(self.is_busy())

    def hideEvent(self, event):
        if self._job is not None and not event.spontaneous():  # Not when the window is only minimized.
            self._background.is_stopped = True
        super().hideEvent(event)

    # ---------- Drawing ----------

    def _draw(self):
        has_result = self.result is not None
        for item in (*self.lines, *self.points, *self.markers):
            item.setVisible(has_result)
        sweep = None if self.inputs is None else self.inputs.sweep
        if not has_result:
            is_missing = self.inputs is not None and sweep is None
            self.summary.setText(_MISSING[self.inputs.setting] if is_missing else "")
            return
        # While other settings are being calculated, the old result keeps its own value.
        latest = self._take_inputs()
        current = (latest if latest.key == self.inputs.key else self.inputs).sweep.current
        openings = self.result[TARGETS[self.target_combo.currentText()]]
        for plot, line, points, marker, values in zip(
            self.plots, self.lines, self.points, self.markers,
            ([opening.height for opening in openings], [opening.width_ui for opening in openings]),
        ):
            line.setData(sweep.values, values)
            points.setData(sweep.values, values)
            marker.setValue(current)
            plot.setLabel("bottom", self._axis())
            plot.setXRange(sweep.values[0], sweep.values[-1], padding=0.02)
            plot.setYRange(0.0, max(*values, 0.1) * 1.1, padding=0)
        self.summary.setText(self._describe(sweep, openings, current))

    def _axis(self):
        if self.inputs.setting != CTLE:
            return _AXES[self.inputs.setting]
        return "CTLE Boost" if self._is_boost() else "CTLE Adc (dB)"

    def _is_boost(self):
        return self.inputs.sweep.configs[0].reference_ctle is None

    def _format(self, value):
        return f"{value:.3f}" if self.inputs.setting != CTLE or self._is_boost() else f"{value:.0f} dB"

    def _describe(self, sweep, openings, current):
        target = self.target_combo.currentText()
        lines = [f"Measured after: {self.inputs.stage}, at an error rate of {target}"]
        heights = np.array([opening.height for opening in openings])
        best = int(np.argmax(heights))
        if heights[best] > 0.0:
            lines.append(
                f"Largest height: {heights[best]:.4f} at {self._format(sweep.values[best])}, "
                f"with a width of {openings[best].width_ui:.3f} UI"
            )
        else:
            lines.append("The eye is closed at every value.")
        for index in np.flatnonzero(np.diff(heights > 0.0)):
            verb = "closes" if heights[index] > 0.0 else "opens"
            first, second = (self._format(sweep.values[index + step]) for step in (0, 1))
            lines.append(f"The eye {verb} between {first} and {second}.")
        is_outside = not sweep.values[0] <= current <= sweep.values[-1]
        lines.append(f"Current value: {self._format(current)}" + (", outside the plot" if is_outside else ""))
        return "\n".join(lines)

    def _point_tip(self, x, y, data):
        return f"{self._format(x)}: {y:.4f}"
