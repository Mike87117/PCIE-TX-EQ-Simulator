"""Window with the statistical eye and the bathtub curve of one tab."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.answer_head import AnswerHead, details_label
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.result_texts import NRZ_EYES, OPENING_TIP, PAM4_EYES, TARGET_TIP, TARGETS, TIME_LABEL
from pcie_eq.statistical_eye import DEFAULT_TARGET, FLOOR, calculate_statistical_eye
from pcie_eq.statistical_view import density_levels, describe_eye, limit_bars, voltage_end
from pcie_eq.window_answers import NO_ANSWER, READING_CROSS, statistical_answer, waiting_answer

__all__ = [
    "POLL_MS", "FollowingWindow", "StatisticalEyePlot", "StatisticalWindow", "line_pen", "make_target_combo", "prepare_plot",
]

PASSED_COLOR, FAILED_COLOR = (90, 220, 90), (255, 80, 80)
UPDATE_DELAY_MS = 200
POLL_MS = 20
# Some settings need seconds, so the calculation runs outside the interface thread. It must not touch
# any Qt object there. The window asks for the result with a timer instead.
_WORKERS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="statistical-eye")


def make_target_combo(is_pam4):
    combo = QComboBox()
    combo.addItems(TARGETS)
    default = DEFAULT_TARGET["PAM4" if is_pam4 else "NRZ"]
    combo.setCurrentText(next(name for name, value in TARGETS.items() if value == default))
    set_tip(combo, TARGET_TIP)
    return combo


def line_pen(color, is_dashed):
    return pg.mkPen(color, width=2, style=Qt.DashLine if is_dashed else Qt.SolidLine)


class FollowingWindow(QDialog):
    """
    Non-modal window that calculates something in the background and follows the settings while it is open.

    A subclass creates its contents, the status label and the head in _build(), takes the settings in _take_inputs(),
    and shows result, which belongs to inputs, in _draw(). _calculate(inputs) must not touch any Qt object.
    result is None if the calculation failed.
    """

    def __init__(self, main_window, title):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._job, self._is_outdated, self._has_failed = None, False, False
        self.inputs = self._job_inputs = self.result = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_DELAY_MS)
        self._timer.timeout.connect(self.update_now)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_job)

    def show_window(self):
        if self.layout() is None:
            self._build()
        self.show()
        self.raise_()
        self.activateWindow()
        self.update_now()

    def is_busy(self):
        return self._job is not None or self._timer.isActive()

    def schedule_update(self):
        """Calculate soon if the window is open. Repeated calls wait for the last one."""
        if self.isVisible():
            self._timer.start()
            self._set_status("Calculating...")

    def hideEvent(self, event):
        if not event.spontaneous():  # Not when the window is only minimized.
            self._timer.stop()  # A change that still waits is calculated when the window opens again.
        super().hideEvent(event)

    def update_now(self):
        self._timer.stop()
        if self._job is not None:
            self._is_outdated = True
        else:
            self._job_inputs = self._take_inputs()
            self._job = self._start(self._job_inputs)
            self._poll.start()
        self._has_failed = False
        if self.result is None:
            self.head.show_answer(waiting_answer())
        self._set_status("Calculating...")

    def _start(self, inputs):
        """Return the future of the calculation."""
        return _WORKERS.submit(self._calculate, inputs)

    def _set_status(self, text):
        self.status.setText(text)
        self.head.set_waiting(self.is_busy())

    def _check_job(self):
        if not self._job.done():
            return
        self._poll.stop()
        job, self._job = self._job, None
        error = job.exception()
        if error is None:
            self._on_calculated(self._job_inputs, job.result())
        if self._is_outdated:
            self._is_outdated = False
            if self.isVisible():
                self.update_now()
            return
        self.inputs, self.result = self._job_inputs, None if error else job.result()
        self._has_failed = error is not None
        self._draw()
        if not self._timer.isActive():
            self._set_status(f"{type(error).__name__}: {error}" if error else "")

    def _missing_answer(self):
        """The answer while there is no result."""
        return NO_ANSWER if self._has_failed else waiting_answer()

    def on_units_changed(self):
        """Show the result in another unit, or with other limits."""
        if self.layout() is not None:
            self._draw()

    def _on_calculated(self, inputs, result):
        """Called for every finished calculation, also if the settings have changed since."""


class StatisticalEyePlot(Plot):
    """The density of a StatisticalEye, with the contour of each eye at the target error rate."""

    def __init__(self, eyes, title):
        super().__init__(title=title)
        self.image = pg.ImageItem()
        self.image.setLookupTable(np.stack([np.linspace(0, 235, 256)] * 3, axis=1).astype(np.uint8))
        self.addItem(self.image)
        self.contours = [self.plot(pen=line_pen(color, is_dashed)) for _, color, is_dashed in eyes]
        self.limit_bars = [self.plot(connect="pairs") for _ in eyes]
        prepare_plot(self)

    def draw(self, eye, target, units):
        """Show an eye, or nothing for None. Returns the voltage that has to be visible."""
        units.show_on(self, TIME_LABEL)
        for item in (self.image, *self.contours):
            item.setVisible(eye is not None)
        for bars in self.limit_bars:
            bars.setVisible(eye is not None and units.is_checked(target))
        if eye is None:
            return 0.0
        levels, limits = density_levels(eye, target)
        self.image.setImage(levels, autoLevels=False, levels=limits)
        time_step, volt_step = eye.offset_ui[1] - eye.offset_ui[0], eye.voltage[1] - eye.voltage[0]
        self.image.setRect(
            eye.offset_ui[0] - time_step / 2, eye.voltage[0] - volt_step / 2,
            time_step * eye.offset_ui.size, volt_step * eye.voltage.size,
        )
        for index, contour in enumerate(self.contours):
            contour.setData(*eye.contour(index, target))
            self._draw_limits(self.limit_bars[index], eye.opening(index, target), units)
        self.setXRange(eye.offset_ui[0], eye.offset_ui[-1], padding=0)
        limit = voltage_end(eye, target)
        self.show_voltage(limit)
        return limit

    @staticmethod
    def _draw_limits(bars, opening, units):
        bars.setData(*limit_bars(opening, units))
        bars.setPen(pg.mkPen(PASSED_COLOR if units.passes(opening) else FAILED_COLOR, width=4))

    def show_voltage(self, limit):
        self.setYRange(-limit, limit, padding=0)


def prepare_plot(plot):
    """Grid, plain axis numbers, and a line at the sampling point."""
    plot.showGrid(x=True, y=True)
    plot.hideButtons()
    for side in ("left", "bottom"):
        plot.getAxis(side).enableAutoSIPrefix(False)
    plot.addItem(pg.InfiniteLine(pos=0.0, pen=pg.mkPen((200, 200, 200), style=Qt.DotLine)))


class StatisticalWindow(FollowingWindow):
    """
    Statistical eye and bathtub curve of one tab.

    inputs() returns (simulation config, stage name).
    """

    def __init__(self, main_window, title, is_pam4, inputs):
        super().__init__(main_window, title)
        self._take_inputs = inputs
        self._eyes = PAM4_EYES if is_pam4 else NRZ_EYES
        self._fixed_units = None

    @staticmethod
    def _calculate(inputs):
        return calculate_statistical_eye(*inputs)

    @property
    def eye(self):
        return self.result

    def _build(self):
        """Create the plots. They would slow down the start of the program, so this waits for the first use."""
        self.target_combo = make_target_combo(self._eyes is PAM4_EYES)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        top = QHBoxLayout()
        top.addWidget(link_label(QLabel("Target Error Rate"), self.target_combo))
        top.addWidget(self.target_combo)
        top.addWidget(self.status, stretch=1)

        self.eye_plot = StatisticalEyePlot(self._eyes, "Statistical Eye (brighter is more likely, logarithmic)")
        self.bathtub_plot = Plot(title="Bathtub Curve")
        self.bathtub_plot.setLabel("left", "Error Rate (power of 10)")
        self.bathtub_plot.addLegend(offset=(0, 10))
        self.bathtubs = [
            self.bathtub_plot.plot(pen=line_pen(color, is_dashed), name=name) for name, color, is_dashed in self._eyes
        ]
        self.target_line = pg.InfiniteLine(
            angle=0, pen=pg.mkPen((200, 200, 200), style=Qt.DashLine),
            label="Target", labelOpts={"position": 0.05, "color": (200, 200, 200)},
        )
        self.bathtub_plot.addItem(self.target_line)
        prepare_plot(self.bathtub_plot)
        self.bathtub_plot.setXLink(self.eye_plot)

        self.summary = details_label()
        set_tip(self.summary, OPENING_TIP)
        self.head = AnswerHead(self.parent(), "Statistical Eye")
        layout = QVBoxLayout(self)
        layout.addWidget(self.head)
        layout.addLayout(top)
        layout.addWidget(self.eye_plot, stretch=3)
        layout.addWidget(self.bathtub_plot, stretch=2)
        layout.addWidget(self.summary)
        resize_within_screen(self, 800, 880, self.parent().screen())

    def show_result(self, eye, stage, units):
        """Draw an eye that was calculated elsewhere, always with these units."""
        self._fixed_units = units
        if self.layout() is None:
            self._build()
        self.inputs, self.result = (None, stage), eye
        self._draw()

    def _draw(self):
        eye, target = self.eye, TARGETS[self.target_combo.currentText()]
        units = self._fixed_units or self.parent().units.for_tab(self._eyes is PAM4_EYES)
        self.eye_plot.draw(eye, target, units)
        time_axis = self.bathtub_plot.getAxis("bottom")
        time_axis.setScale(units.time_scale)
        self.bathtub_plot.setLabel("bottom", TIME_LABEL + units.time_unit)
        for item in (self.target_line, *self.bathtubs):
            item.setVisible(eye is not None)
        if eye is None:
            self.summary.setText("")
            self.head.add_reading()
            self.head.show_answer(self._missing_answer())
            return

        is_pam4, target_text = self._eyes is PAM4_EYES, self.target_combo.currentText()
        self.head.add_reading(*[READING_CROSS] * units.is_checked(target))
        self.head.show_answer(statistical_answer(eye, is_pam4, target, target_text, units))
        for index, line in enumerate(self.bathtubs):
            line.setData(eye.offset_ui, np.log10(eye.bathtub(index)))
        lines = describe_eye(eye, self._eyes, self.inputs[1], target, target_text, units)
        self.summary.setText("\n".join(lines))
        self.target_line.setValue(np.log10(target))
        self.bathtub_plot.setYRange(np.log10(FLOOR), 0.0, padding=0.02)
