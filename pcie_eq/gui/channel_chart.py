"""Window showing a channel's impulse response, gain against frequency, and pulse cursors."""

import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDialog, QLabel, QVBoxLayout

from pcie_eq.channel_view import (
    CTLE_COLOR, CURSORS, CURSOR_TITLE, GAIN_TITLE, IMPULSE_LABEL, IMPULSE_TITLE, MAX_FREQUENCY, STAGE_COLORS, cursor_name,
)
from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.help_texts import CURSOR_TIP

__all__ = ["ChannelChart"]


class ChannelChart(QDialog):
    """Non-modal chart window. It follows its tab's channel settings while it is open."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        resize_within_screen(self, 760, 820, parent.window().screen())

        self.summary = QLabel()
        self.impulse_plot = Plot(title=IMPULSE_TITLE)
        self.impulse_plot.setLabel("bottom", "Time (UI)")
        self.impulse_plot.setLabel("left", IMPULSE_LABEL)
        self.gain_plot = Plot(title=GAIN_TITLE)
        self.gain_plot.setLabel("bottom", "Frequency / Symbol Rate")
        self.gain_plot.setLabel("left", "Gain (dB)")
        # Gains fall with frequency, so the lower left corner stays free.
        self.gain_legend = self.gain_plot.addLegend(offset=(70, -10))
        self.cursor_plot = Plot(title=CURSOR_TITLE)
        self.cursor_plot.setLabel("left", "Amplitude")
        ticks = [(k, cursor_name(k)) for k in CURSORS]
        self.cursor_plot.getAxis("bottom").setTicks([ticks])
        self.cursor_plot.addLegend(offset=(-10, 10))
        self.cursor_plot.setXRange(CURSORS[0] - 0.6, CURSORS[-1] + 0.6, padding=0)
        self.cursor_bars = {}
        self.cursor_summary = QLabel()
        set_tip(self.cursor_summary, CURSOR_TIP)
        for plot in (self.impulse_plot, self.gain_plot, self.cursor_plot):
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            # The axis would otherwise count in thousandths, and show 500 for the 0.5 in the summary.
            plot.getAxis("left").enableAutoSIPrefix(False)
        self.impulse_curve = self.impulse_plot.plot(pen=pg.mkPen(STAGE_COLORS[0], width=2))
        # The colors of the cursor bars: the channel, and the signal after CTLE.
        self.gain_curve = self.gain_plot.plot(pen=pg.mkPen(STAGE_COLORS[0], width=2), name="Channel")
        self.ctle_curve = self.gain_plot.plot(pen=pg.mkPen(CTLE_COLOR, width=2, style=Qt.DashLine), name="CTLE")
        self.total_curve = self.gain_plot.plot(pen=pg.mkPen(STAGE_COLORS[1], width=2), name="Channel + CTLE")
        self.gain_plot.addItem(pg.InfiniteLine(
            pos=0.5, pen=pg.mkPen("y", style=Qt.DashLine), label="Nyquist", labelOpts={"position": 0.9, "color": "y"}
        ))

        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.impulse_plot)
        layout.addWidget(self.gain_plot)
        layout.addWidget(self.cursor_plot)
        layout.addWidget(self.cursor_summary)

    def show_channel(self, description, view):
        """Draw a ChannelView. description names the channel."""
        self.summary.setText(view.describe(description))
        time, weights = view.impulse
        self.impulse_curve.setData(time, weights)
        self.impulse_plot.setXRange(time[0], time[-1], padding=0)

        frequency, gains = view.gains
        for item in (self.ctle_curve, self.total_curve, self.gain_legend):
            item.setVisible(len(gains) > 1)
        for curve, gain in zip((self.gain_curve, self.ctle_curve, self.total_curve), gains):
            curve.setData(frequency, gain)
        self.gain_plot.setXRange(0, MAX_FREQUENCY, padding=0)
        self.gain_plot.setYRange(*view.gain_range)
        self._show_cursors(view)

    def _show_cursors(self, view):
        for color, (name, x, heights, width) in zip(STAGE_COLORS, view.bars()):
            if name not in self.cursor_bars:
                bars = pg.BarGraphItem(x=[0], height=[0], width=width, brush=color, pen=None, name=name)
                self.cursor_plot.addItem(bars)
                self.cursor_bars[name] = bars
            self.cursor_bars[name].setOpts(x=x, height=heights, width=width)
        self.cursor_summary.setText("\n".join(view.describe_cursors()))
