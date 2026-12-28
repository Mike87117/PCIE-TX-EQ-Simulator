"""Window with the impedance along an S-parameter channel (TDR), and its reflections against frequency."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.channel_menu import CASCADE
from pcie_eq.gui.help_language import explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.plot_zoom import PlotZoom
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.tdr import calculate_tdr

__all__ = ["TdrWindow"]

FASTEST = "Fastest"
RISE_TIMES_PS = (FASTEST, "10", "20", "35", "50", "100", "200")
INPUT_PEN = pg.mkPen((80, 170, 255), width=2)
OUTPUT_PEN = pg.mkPen((255, 165, 0), width=2, style=Qt.DashLine)
MARK_PEN = pg.mkPen((190, 190, 190), style=Qt.DashLine)
PART_COLOR = (150, 200, 150)
PART_PEN = pg.mkPen(PART_COLOR, style=Qt.DotLine)
LOWEST_DB = -60.0


class TdrWindow(QDialog):
    """Non-modal window that follows the channel of its tab while it is open. channel_menu() returns the ChannelMenu."""

    def __init__(self, main_window, title, channel_menu):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._channel_menu = channel_menu
        self._shown = None
        self.result = None

    def _build(self):
        self.rise_combo = QComboBox()
        self.rise_combo.addItems(RISE_TIMES_PS)
        set_tip(
            self.rise_combo,
            "How fast the test edge rises from 20% to 80%. A faster edge shows shorter parts of the channel.\n"
            "Fastest: as fast as the highest frequency in the file allows. A faster choice than that is not used."
        )
        self.rise_combo.currentIndexChanged.connect(self._draw)
        top = QHBoxLayout()
        top.addWidget(link_label(QLabel("Rise Time (ps)"), self.rise_combo))
        top.addWidget(self.rise_combo)
        top.addStretch()

        self.impedance_plot = Plot(title="Impedance along the Channel")
        self.impedance_plot.setLabel("bottom", "Delay from the Input, One Way (ps)")
        self.impedance_plot.setLabel("left", "Impedance (Ω)")
        self.reflection_plot = Plot(title="Reflection (return loss is the drop below 0 dB)")
        self.reflection_plot.setLabel("bottom", "Frequency (GHz)")
        self.reflection_plot.setLabel("left", "Reflected (dB)")
        self.curves = {}
        for plot in (self.impedance_plot, self.reflection_plot):
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            plot.addLegend(offset=(-90, 10) if plot is self.impedance_plot else (-10, -10))
            self.curves[plot] = [
                plot.plot(pen=pen, name=name) for name, pen in (("From input", INPUT_PEN), ("From output", OUTPUT_PEN))
            ]
        self.impedance_zoom, self.reflection_zoom = PlotZoom(self.impedance_plot), PlotZoom(self.reflection_plot)
        self.reference_line = pg.InfiniteLine(angle=0, pen=MARK_PEN)
        # The labels are below the legend and next to the lines, inside the channel.
        self.input_line = pg.InfiniteLine(
            pos=0, pen=MARK_PEN, label="Input", labelOpts={"position": 0.06, "anchors": [(0, 0.5), (0, 0.5)]}
        )
        self.output_line = pg.InfiniteLine(
            pen=MARK_PEN, label="Output", labelOpts={"position": 0.06, "anchors": [(1, 0.5), (1, 0.5)]}
        )
        self.nyquist_line = pg.InfiniteLine(
            pen=pg.mkPen("y", style=Qt.DashLine), label="Nyquist", labelOpts={"position": 0.9, "color": "y"}
        )
        for line in (self.reference_line, self.input_line, self.output_line):
            self.impedance_plot.addItem(line, ignoreBounds=True)
        self.reflection_plot.addItem(self.nyquist_line, ignoreBounds=True)

        self.part_marks = []

        self.message = explanation_label("")
        self.summary = QLabel()
        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["Impedance Profile (TDR)"]))
        layout.addLayout(top)
        layout.addWidget(self.message)
        layout.addWidget(self.impedance_plot, stretch=3)
        layout.addWidget(self.reflection_plot, stretch=2)
        layout.addWidget(self.summary)
        layout.addStretch()  # Keeps the message at the top while there is no plot.
        resize_within_screen(self, 760, 760, self.parent().screen())

    def show_window(self):
        if self.layout() is None:
            self._build()
        self.show()
        self.raise_()
        self.activateWindow()
        self.follow_settings()

    def follow_settings(self):
        """Draw again if the window is open and the file, its port pairs or the data rate has changed."""
        if not self.isVisible():
            return
        menu = self._channel_menu()
        used = menu.s_parameters
        if self._shown is None or self._shown[0] is not (used and used[0]) or self._shown[1] != menu.rate:
            self._shown = used and used[0], menu.rate
            self.impedance_zoom.reset()
            self.reflection_zoom.reset()
            self._draw()

    def _draw(self):
        menu = self._channel_menu()
        data, name = menu.s_parameters or (None, "")
        self.result, message = None, ""
        if data is None:
            message = (
                "The channel has no reflections to show. In the main window, choose S-parameters (.s2p, .s4p) as the "
                "Channel Model and load a file, or choose Cascaded Parts."
            )
        elif data.reflection is None:
            message = (
                "The settings file is from an older version, which did not save the reflections. Load the S-parameter "
                "file again."
            )
        else:
            chosen = self.rise_combo.currentText()
            try:
                self.result = calculate_tdr(data, 0.0 if chosen == FASTEST else float(chosen) * 1e-12)
            except ValueError as error:
                message = str(error)
        set_explanation(self.message, message)
        self.message.setVisible(bool(message))
        self._draw_impedance(data)
        self._draw_parts(menu.part_ends)
        lines = self._draw_reflection(data, menu.symbol_rate / 2)
        if data is not None and data.reflection is not None:
            lines = [*self._describe(data, name), *lines]
        self.summary.setText("\n".join(lines))

    def _draw_impedance(self, data):
        result = self.result
        self.impedance_plot.setVisible(result is not None)
        if result is None:
            return
        position = result.position_s * 1e12
        for curve, ohm in zip(self.curves[self.impedance_plot], (result.near_ohm, result.far_ohm)):
            curve.setData(position, ohm)
        self.reference_line.setPos(data.reference_ohm)
        self.output_line.setPos(result.delay_s * 1e12)
        # At least 15% around the reference, so that a good channel does not look bad.
        both = np.concatenate([result.near_ohm, result.far_ohm])
        margin = 0.05 * (both.max() - both.min())
        self.impedance_zoom.show(
            "impedance", (position[0], position[-1]),
            (min(both.min() - margin, 0.85 * data.reference_ohm), max(both.max() + margin, 1.15 * data.reference_ohm)), 0,
        )

    def _draw_parts(self, ends):
        """Name the parts of the channel. A line shows where each one starts."""
        for mark in self.part_marks:
            self.impedance_plot.removeItem(mark)
        self.part_marks = []
        if self.result is None:
            return
        starts = [0.0, *(end for _, end in ends)]
        for index, ((name, _), start) in enumerate(zip(ends, starts)):
            # Above the names of the ends, and below the legend. Two heights keep the names of short parts apart.
            mark = pg.InfiniteLine(
                pos=start * self.result.delay_s * 1e12, pen=PART_PEN, label=name.replace("{", "{{").replace("}", "}}"),
                labelOpts={"position": 0.19 - 0.06 * (index % 2), "anchors": [(0, 0.5), (0, 0.5)], "color": PART_COLOR},
            )
            self.impedance_plot.addItem(mark, ignoreBounds=True)
            self.part_marks.append(mark)

    def _draw_reflection(self, data, nyquist):
        """Draw the reflections, and return a line about their largest values."""
        has_data = data is not None and data.reflection is not None
        self.reflection_plot.setVisible(has_data)
        if not has_data:
            return []
        frequency = data.frequency_hz / 1e9
        sizes = [20 * np.log10(np.maximum(np.abs(curve), 1e-9)) for curve in data.reflection]
        for curve, size in zip(self.curves[self.reflection_plot], sizes):
            curve.setData(frequency, size)
        self.nyquist_line.setPos(nyquist / 1e9)
        lowest = max(LOWEST_DB, min(-30.0, *(size.min() for size in sizes)))
        self.reflection_zoom.show("reflection", (0.0, frequency[-1]), (lowest, 3.0), 0)
        used = data.frequency_hz <= nyquist
        largest = [f"{size[used].max():.1f} dB from the {end}" for size, end in zip(sizes, ("input", "output"))]
        return [f"Largest reflection up to Nyquist ({nyquist / 1e9:g} GHz): {', '.join(largest)}"]

    def _describe(self, data, name):
        shown = name if len(name) <= 40 else name[:37] + "..."
        kind = f"SDD11 and SDD22, ports {data.port_pairs}" if data.port_pairs else "S11 and S22"
        if name == CASCADE:
            kind = "SDD11 and SDD22"
        lines = [f"{shown}: {kind}, reference {data.reference_ohm:g} Ω"]
        if self.result is not None:
            result = self.result
            low, high = result.extremes()
            is_limited = self.rise_combo.currentText() in RISE_TIMES_PS[1:] and (
                result.rise_time_s > 1.001e-12 * float(self.rise_combo.currentText())
            )
            limit = ", the fastest for this file" if is_limited else ""
            lines += [
                f"Channel delay: {result.delay_s * 1e12:.0f} ps one way   Rise time: {result.rise_time_s * 1e12:.1f} ps{limit}",
                f"Lowest impedance: {low[0]:.1f} Ω at {low[1] * 1e12:.0f} ps   "
                f"Highest: {high[0]:.1f} Ω at {high[1] * 1e12:.0f} ps",
            ]
        return lines
