"""Window showing a channel's impulse response and gain against frequency."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtWidgets import QDialog, QLabel, QVBoxLayout

from pcie_eq.channel_response import measure_channel_response
from pcie_eq.gui.constants import SPB

__all__ = ["ChannelChart"]

MAX_FREQUENCY = 1.0


def _two_decimals(value):
    return f"{round(float(value), 2) + 0.0:.2f}"  # Adding 0.0 turns -0.0 into 0.0.


class ChannelChart(QDialog):
    """Non-modal chart window. It follows its tab's channel settings while it is open."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(700, 600)

        self.summary = QLabel()
        self.impulse_plot = pg.PlotWidget(title="Impulse Response")
        self.impulse_plot.setLabel("bottom", "Time (UI)")
        self.impulse_plot.setLabel("left", "Weight per 1/32 UI")
        self.gain_plot = pg.PlotWidget(title="Channel Gain (insertion loss is the drop below 0 dB)")
        self.gain_plot.setLabel("bottom", "Frequency / Symbol Rate")
        self.gain_plot.setLabel("left", "Gain (dB)")
        for plot in (self.impulse_plot, self.gain_plot):
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
        self.impulse_curve = self.impulse_plot.plot(pen=pg.mkPen((50, 150, 255), width=2))
        self.gain_curve = self.gain_plot.plot(pen=pg.mkPen((50, 150, 255), width=2))
        self.gain_plot.addItem(pg.InfiniteLine(
            pos=0.5, pen=pg.mkPen("y", style=Qt.DashLine), label="Nyquist", labelOpts={"position": 0.9, "color": "y"}
        ))

        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.impulse_plot)
        layout.addWidget(self.gain_plot)

        # An open chart would otherwise outlive the main window and keep the program running.
        self._main_window = parent.window()
        self._main_window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self._main_window and event.type() == QEvent.Close:
            self.close()
        return super().eventFilter(watched, event)

    def show_channel(self, description, config):
        response = measure_channel_response(config, SPB)
        self.summary.setText(
            f"Channel: {description}    DC gain: {_two_decimals(response.gain_db[0])} dB    "
            f"Loss at Nyquist: {_two_decimals(response.nyquist_loss_db)} dB"
        )

        # Leave out the flat ends, but always show at least 1 UI on each side of the response.
        size = np.abs(response.impulse)
        visible = np.flatnonzero(size > 1e-3 * size.max())
        first = max(0, visible[0] - SPB)
        last = min(size.size, visible[-1] + SPB + 1)
        self.impulse_curve.setData(response.time_ui[first:last], response.impulse[first:last])
        self.impulse_plot.setXRange(response.time_ui[first], response.time_ui[last - 1], padding=0)

        shown = response.frequency <= MAX_FREQUENCY
        gain = response.gain_db[shown]
        self.gain_curve.setData(response.frequency[shown], gain)
        self.gain_plot.setXRange(0, MAX_FREQUENCY, padding=0)
        self.gain_plot.setYRange(max(-60.0, min(-10.0, gain.min())), max(3.0, gain.max() + 3.0))
