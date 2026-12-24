"""Window showing a channel's impulse response, gain against frequency, and pulse cursors."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtWidgets import QDialog, QLabel, QVBoxLayout

from pcie_eq.channel_response import measure_channel_response
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.screen_fit import resize_within_screen

__all__ = ["ChannelChart"]

MAX_FREQUENCY = 1.0
FIRST_CURSOR, LAST_CURSOR = -3, 10
STAGE_COLORS = ((50, 150, 255), (255, 165, 0), (90, 200, 90))


def _fixed(value, digits):
    return f"{round(float(value), digits) + 0.0:.{digits}f}"  # Adding 0.0 turns -0.0 into 0.0.


def _cursor_name(k):
    return "Main" if k == 0 else f"Pre{-k}" if k < 0 else f"Post{k}"


class ChannelChart(QDialog):
    """Non-modal chart window. It follows its tab's channel settings while it is open."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        resize_within_screen(self, 760, 820, parent.window().screen())

        self.summary = QLabel()
        self.impulse_plot = pg.PlotWidget(title="Impulse Response")
        self.impulse_plot.setLabel("bottom", "Time (UI)")
        self.impulse_plot.setLabel("left", "Weight per 1/32 UI")
        self.gain_plot = pg.PlotWidget(title="Channel Gain (insertion loss is the drop below 0 dB)")
        self.gain_plot.setLabel("bottom", "Frequency / Symbol Rate")
        self.gain_plot.setLabel("left", "Gain (dB)")
        self.cursor_plot = pg.PlotWidget(title="Pulse Cursors (after TX EQ)")
        self.cursor_plot.setLabel("left", "Amplitude")
        ticks = [(k, _cursor_name(k)) for k in range(FIRST_CURSOR, LAST_CURSOR + 1)]
        self.cursor_plot.getAxis("bottom").setTicks([ticks])
        self.cursor_plot.addLegend(offset=(-10, 10))
        self.cursor_plot.setXRange(FIRST_CURSOR - 0.6, LAST_CURSOR + 0.6, padding=0)
        self.cursor_bars = {}
        self.cursor_summary = QLabel()
        self.cursor_summary.setToolTip(
            "ISI sum adds the size of every cursor except Main. Smaller is better.\n"
            "The DFE stage assumes that all earlier decisions are correct.\n"
            "NRZ TX EQ is not a linear filter, so NRZ cursors use its best linear fit for random bits."
        )
        for plot in (self.impulse_plot, self.gain_plot, self.cursor_plot):
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            # The axis would otherwise count in thousandths, and show 500 for the 0.5 in the summary.
            plot.getAxis("left").enableAutoSIPrefix(False)
        self.impulse_curve = self.impulse_plot.plot(pen=pg.mkPen((50, 150, 255), width=2))
        self.gain_curve = self.gain_plot.plot(pen=pg.mkPen((50, 150, 255), width=2))
        self.gain_plot.addItem(pg.InfiniteLine(
            pos=0.5, pen=pg.mkPen("y", style=Qt.DashLine), label="Nyquist", labelOpts={"position": 0.9, "color": "y"}
        ))

        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.impulse_plot)
        layout.addWidget(self.gain_plot)
        layout.addWidget(self.cursor_plot)
        layout.addWidget(self.cursor_summary)

        # An open chart would otherwise outlive the main window and keep the program running.
        self._main_window = parent.window()
        self._main_window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self._main_window and event.type() == QEvent.Close:
            self.close()
        return super().eventFilter(watched, event)

    def show_channel(self, description, config, cursor_stages):
        """Draw the channel. cursor_stages turns its response into {stage name: {k: cursor}}."""
        response = measure_channel_response(config, SPB)
        self._show_cursors(cursor_stages(response))
        self.summary.setText(
            f"Channel: {description}    DC gain: {_fixed(response.gain_db[0], 2)} dB    "
            f"Loss at Nyquist: {_fixed(response.nyquist_loss_db, 2)} dB"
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

    def _show_cursors(self, stages):
        shown = np.arange(FIRST_CURSOR, LAST_CURSOR + 1)
        width = 0.8 / len(stages)
        lines = []
        for index, (name, cursors) in enumerate(stages.items()):
            if name not in self.cursor_bars:
                bars = pg.BarGraphItem(x=[0], height=[0], width=width, brush=STAGE_COLORS[index], pen=None, name=name)
                self.cursor_plot.addItem(bars)
                self.cursor_bars[name] = bars
            self.cursor_bars[name].setOpts(
                x=shown + (index - (len(stages) - 1) / 2) * width, height=[cursors[k] for k in shown], width=width
            )
            isi = sum(abs(value) for k, value in cursors.items() if k != 0)
            values = "   ".join(f"{_cursor_name(k)} {_fixed(cursors[k], 3)}" for k in range(-1, 4))
            lines.append(f"{name}:   {values}   ISI sum {isi:.3f}")
        self.cursor_summary.setText("\n".join(lines))
