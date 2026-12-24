"""Window with the statistical eye and the bathtub curve of one tab."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.statistical_eye import DEFAULT_TARGET, FLOOR, calculate_statistical_eye

__all__ = ["NRZ_EYES", "PAM4_EYES", "POLL_MS", "TARGETS", "StatisticalWindow", "format_rate", "make_target_combo"]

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


class StatisticalWindow(QDialog):
    """
    Non-modal window. It follows its tab's settings while it is open.

    inputs() returns (simulation config, stage name).
    """

    def __init__(self, main_window, title, is_pam4, inputs):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._inputs = inputs
        self._eyes = PAM4_EYES if is_pam4 else NRZ_EYES
        self._job, self._is_outdated = None, False
        self.eye = None
        self._stage = self._job_stage = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_DELAY_MS)
        self._timer.timeout.connect(self.update_now)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_job)
        # An open window would otherwise outlive the main window and keep the program running.
        main_window.installEventFilter(self)

    def _build(self):
        """Create the plots. They would slow down the start of the program, so this waits for the first use."""
        is_pam4 = self._eyes is PAM4_EYES
        self.target_combo = make_target_combo(is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        top = QHBoxLayout()
        top.addWidget(QLabel("Target Error Rate"))
        top.addWidget(self.target_combo)
        top.addWidget(self.status, stretch=1)

        self.eye_plot = pg.PlotWidget(title="Statistical Eye (brighter is more likely, logarithmic)")
        self.eye_plot.setLabel("bottom", "Time from Sampling Point (UI)")
        self.eye_plot.setLabel("left", "Voltage")
        self.image = pg.ImageItem()
        self.image.setLookupTable(np.stack([np.linspace(0, 235, 256)] * 3, axis=1).astype(np.uint8))
        self.eye_plot.addItem(self.image)
        self.bathtub_plot = pg.PlotWidget(title="Bathtub Curve")
        self.bathtub_plot.setLabel("bottom", "Time from Sampling Point (UI)")
        self.bathtub_plot.setLabel("left", "Error Rate (power of 10)")
        self.bathtub_plot.addLegend(offset=(0, 10))
        self.contours, self.bathtubs = [], []
        for name, color, style in self._eyes:
            pen = pg.mkPen(color, width=2, style=style)
            self.contours.append(self.eye_plot.plot(pen=pen))
            self.bathtubs.append(self.bathtub_plot.plot(pen=pen, name=name))
        self.target_line = pg.InfiniteLine(
            angle=0, pen=pg.mkPen((200, 200, 200), style=Qt.DashLine),
            label="Target", labelOpts={"position": 0.05, "color": (200, 200, 200)},
        )
        self.bathtub_plot.addItem(self.target_line)
        for plot in (self.eye_plot, self.bathtub_plot):
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            for side in ("left", "bottom"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            plot.addItem(pg.InfiniteLine(pos=0.0, pen=pg.mkPen((200, 200, 200), style=Qt.DotLine)))
        self.bathtub_plot.setXLink(self.eye_plot)

        self.summary = QLabel()
        self.summary.setToolTip(
            "Height: range of thresholds that reach the target at the sampling point.\n"
            "Width: range of sampling times that reach it with the threshold in the middle of the eye."
        )
        note = QLabel(NOTE)
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.eye_plot, stretch=3)
        layout.addWidget(self.bathtub_plot, stretch=2)
        layout.addWidget(self.summary)
        layout.addWidget(note)
        resize_within_screen(self, 760, 820, self.parent().screen())

    def eventFilter(self, watched, event):
        if watched is self.parent() and event.type() == QEvent.Close:
            self.close()
        return super().eventFilter(watched, event)

    def show_eye(self):
        if self.layout() is None:
            self._build()
        self.show()
        self.raise_()
        self.activateWindow()
        self.update_now()

    def show_result(self, eye, stage):
        """Draw an eye that was calculated elsewhere."""
        if self.layout() is None:
            self._build()
        self.eye, self._stage = eye, stage
        self._draw()

    def is_busy(self):
        return self._job is not None or self._timer.isActive()

    def schedule_update(self):
        """Calculate soon if the window is open. Repeated calls wait for the last one."""
        if self.isVisible():
            self.status.setText("Calculating...")
            self._timer.start()

    def update_now(self):
        self._timer.stop()
        self.status.setText("Calculating...")
        if self._job is not None:
            self._is_outdated = True
            return
        config, self._job_stage = self._inputs()
        self._job = _WORKERS.submit(calculate_statistical_eye, config, self._job_stage)
        self._poll.start()

    def _check_job(self):
        if not self._job.done():
            return
        self._poll.stop()
        job, self._job = self._job, None
        if self._is_outdated:
            self._is_outdated = False
            if self.isVisible():
                self.update_now()
            return
        error = job.exception()
        self.eye, self._stage = None if error else job.result(), self._job_stage
        self._draw()
        if not self._timer.isActive():
            self.status.setText(f"{type(error).__name__}: {error}" if error else "")

    def _draw(self):
        eye, target = self.eye, TARGETS[self.target_combo.currentText()]
        for item in (self.image, self.target_line, *self.contours, *self.bathtubs):
            item.setVisible(eye is not None)
        if eye is None:
            self.summary.setText("")
            return

        # From the smallest probability that the target can notice to the largest one.
        lowest = np.log10(target) - 1.0
        levels = np.log10(np.maximum(eye.density, 10 ** lowest))
        self.image.setImage(levels, autoLevels=False, levels=(lowest, max(levels.max(), lowest + 1.0)))
        time_step, volt_step = eye.offset_ui[1] - eye.offset_ui[0], eye.voltage[1] - eye.voltage[0]
        self.image.setRect(
            eye.offset_ui[0] - time_step / 2, eye.voltage[0] - volt_step / 2,
            time_step * eye.offset_ui.size, volt_step * eye.voltage.size,
        )
        visible = np.abs(eye.voltage[eye.density.max(axis=0) > target / 10])
        limit = 1.05 * visible.max()
        self.eye_plot.setYRange(-limit, limit, padding=0)
        self.eye_plot.setXRange(eye.offset_ui[0], eye.offset_ui[-1], padding=0)

        lines = [f"Measured after: {self._stage}, at an error rate of {self.target_combo.currentText()}"]
        for index, (name, _, _) in enumerate(self._eyes):
            self.contours[index].setData(*eye.contour(index, target))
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
