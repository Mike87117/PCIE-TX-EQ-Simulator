"""Window with the statistical eye and the bathtub curve of one tab."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.statistical_eye import DEFAULT_TARGET, FLOOR, calculate_statistical_eye

__all__ = [
    "NOTE", "NRZ_EYES", "OPENING_TIP", "PAM4_EYES", "POLL_MS", "TARGETS", "FollowingWindow", "StatisticalEyePlot",
    "StatisticalWindow", "format_rate", "make_target_combo",
]

UPDATE_DELAY_MS = 200
POLL_MS = 20
# Some settings need seconds, so the calculation runs outside the interface thread. It must not touch
# any Qt object there. The window asks for the result with a timer instead.
_WORKERS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="statistical-eye")
TARGETS = {"1e-4": 1e-4, "1e-6": 1e-6, "1e-9": 1e-9, "1e-12": 1e-12}
NRZ_EYES = (("Eye", (255, 165, 0), Qt.SolidLine),)
# From the lowest eye. The outer two are often equal, so one of them is dashed to keep both visible.
PAM4_EYES = (("Lower", (255, 165, 0), Qt.SolidLine), ("Middle", (90, 200, 90), Qt.SolidLine),
             ("Upper", (80, 170, 255), Qt.DashLine))
NOTE = (
    "Calculated for endless random data, so the test pattern has no influence. "
    "Jitter is not limited here, and all earlier DFE decisions count as correct. "
    "This is a teaching model and not a compliance result."
)
OPENING_TIP = (
    "Height: range of thresholds that reach the target at the sampling point.\n"
    "Width: range of sampling times that reach it with the threshold in the middle of the eye."
)


def format_rate(value):
    return f"below {FLOOR:.0e}" if value <= FLOOR else f"{value:.1e}"


def make_target_combo(is_pam4):
    combo = QComboBox()
    combo.addItems(TARGETS)
    default = DEFAULT_TARGET["PAM4" if is_pam4 else "NRZ"]
    combo.setCurrentText(next(name for name, value in TARGETS.items() if value == default))
    combo.setToolTip(
        "Height and width are measured where decisions are wrong at most this often.\n"
        "PCIe uses 1e-12 up to 32 GT/s, and 1e-6 at 64 GT/s, where errors are corrected afterwards."
    )
    return combo


class FollowingWindow(QDialog):
    """
    Non-modal window that calculates something in the background and follows the settings while it is open.

    A subclass creates its contents and the status label in _build(), takes the settings in _take_inputs(),
    and shows result, which belongs to inputs, in _draw(). _calculate(inputs) must not touch any Qt object.
    result is None if the calculation failed.
    """

    def __init__(self, main_window, title):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._job, self._is_outdated = None, False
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

    def update_now(self):
        self._timer.stop()
        if self._job is not None:
            self._is_outdated = True
        else:
            self._job_inputs = self._take_inputs()
            self._job = self._start(self._job_inputs)
            self._poll.start()
        self._set_status("Calculating...")

    def _start(self, inputs):
        """Return the future of the calculation."""
        return _WORKERS.submit(self._calculate, inputs)

    def _set_status(self, text):
        self.status.setText(text)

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
        self._draw()
        if not self._timer.isActive():
            self._set_status(f"{type(error).__name__}: {error}" if error else "")

    def _on_calculated(self, inputs, result):
        """Called for every finished calculation, also if the settings have changed since."""


class StatisticalEyePlot(pg.PlotWidget):
    """The density of a StatisticalEye, with the contour of each eye at the target error rate."""

    def __init__(self, eyes, title):
        super().__init__(title=title)
        self.setLabel("bottom", "Time from Sampling Point (UI)")
        self.setLabel("left", "Voltage")
        self.image = pg.ImageItem()
        self.image.setLookupTable(np.stack([np.linspace(0, 235, 256)] * 3, axis=1).astype(np.uint8))
        self.addItem(self.image)
        self.contours = [self.plot(pen=pg.mkPen(color, width=2, style=style)) for _, color, style in eyes]
        prepare_plot(self)

    def draw(self, eye, target):
        """Show an eye, or nothing for None. Returns the voltage that has to be visible."""
        for item in (self.image, *self.contours):
            item.setVisible(eye is not None)
        if eye is None:
            return 0.0
        # From the smallest probability that the target can notice to the largest one.
        lowest = np.log10(target) - 1.0
        levels = np.log10(np.maximum(eye.density, 10 ** lowest))
        self.image.setImage(levels, autoLevels=False, levels=(lowest, max(levels.max(), lowest + 1.0)))
        time_step, volt_step = eye.offset_ui[1] - eye.offset_ui[0], eye.voltage[1] - eye.voltage[0]
        self.image.setRect(
            eye.offset_ui[0] - time_step / 2, eye.voltage[0] - volt_step / 2,
            time_step * eye.offset_ui.size, volt_step * eye.voltage.size,
        )
        for index, contour in enumerate(self.contours):
            contour.setData(*eye.contour(index, target))
        self.setXRange(eye.offset_ui[0], eye.offset_ui[-1], padding=0)
        limit = 1.05 * np.abs(eye.voltage[eye.density.max(axis=0) > target / 10]).max()
        self.show_voltage(limit)
        return limit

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
        top.addWidget(QLabel("Target Error Rate"))
        top.addWidget(self.target_combo)
        top.addWidget(self.status, stretch=1)

        self.eye_plot = StatisticalEyePlot(self._eyes, "Statistical Eye (brighter is more likely, logarithmic)")
        self.bathtub_plot = pg.PlotWidget(title="Bathtub Curve")
        self.bathtub_plot.setLabel("bottom", "Time from Sampling Point (UI)")
        self.bathtub_plot.setLabel("left", "Error Rate (power of 10)")
        self.bathtub_plot.addLegend(offset=(0, 10))
        self.bathtubs = [
            self.bathtub_plot.plot(pen=pg.mkPen(color, width=2, style=style), name=name)
            for name, color, style in self._eyes
        ]
        self.target_line = pg.InfiniteLine(
            angle=0, pen=pg.mkPen((200, 200, 200), style=Qt.DashLine),
            label="Target", labelOpts={"position": 0.05, "color": (200, 200, 200)},
        )
        self.bathtub_plot.addItem(self.target_line)
        prepare_plot(self.bathtub_plot)
        self.bathtub_plot.setXLink(self.eye_plot)

        self.summary = QLabel()
        self.summary.setToolTip(OPENING_TIP)
        note = QLabel(NOTE)
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.eye_plot, stretch=3)
        layout.addWidget(self.bathtub_plot, stretch=2)
        layout.addWidget(self.summary)
        layout.addWidget(note)
        resize_within_screen(self, 760, 820, self.parent().screen())

    def show_result(self, eye, stage):
        """Draw an eye that was calculated elsewhere."""
        if self.layout() is None:
            self._build()
        self.inputs, self.result = (None, stage), eye
        self._draw()

    def _draw(self):
        eye, target = self.eye, TARGETS[self.target_combo.currentText()]
        self.eye_plot.draw(eye, target)
        for item in (self.target_line, *self.bathtubs):
            item.setVisible(eye is not None)
        if eye is None:
            self.summary.setText("")
            return

        lines = [f"Measured after: {self.inputs[1]}, at an error rate of {self.target_combo.currentText()}"]
        for index, (name, _, _) in enumerate(self._eyes):
            self.bathtubs[index].setData(eye.offset_ui, np.log10(eye.bathtub(index)))
            found = eye.opening(index, target)
            if found.height > 0.0:
                size = f"height {found.height:.4f}   width {found.width_ui:.3f} UI"
            else:
                elsewhere = eye.nearest_open_time(index, target)
                size = "closed" if elsewhere is None else f"closed here, but open at {elsewhere:+.2f} UI"
            lines.append(f"{name}:   {size}   Error rate at the sampling point: {format_rate(found.error_rate)}")
        self.summary.setText("\n".join(lines))
        self.target_line.setValue(np.log10(target))
        self.bathtub_plot.setYRange(np.log10(FLOOR), 0.0, padding=0.02)
