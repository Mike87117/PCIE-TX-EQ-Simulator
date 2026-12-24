"""Arrangement of plots, status panel, and controls shared by the NRZ and PAM4 tabs."""

import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QScrollArea, QSplitter, QStyle, QVBoxLayout, QWidget

__all__ = ["CHANNEL_COLOR", "add_wave_legend", "arrange_tab", "make_compact", "set_eye_title"]

CONTROLS_WIDTH = 440
# As in the channel chart. White would look like the transmitter, above all with noise.
CHANNEL_COLOR = (50, 150, 255)
PROBLEM_COLOR = "#ff8a80"
# Room for the longest status text in its smallest size. The controls give way first.
RESULTS_MIN_WIDTH = 571


def make_compact(layout):
    """Reduce the space between rows, so that all controls fit on a 720 pixel high screen."""
    layout.setContentsMargins(9, 4, 9, 4)
    layout.setSpacing(4)


def arrange_tab(tab, wave_plot, eye_plot, status_panel, controls):
    """
    Put the controls in a column on the left, and the plots with the status panel on the right.

    Side by side, every control fits without scrolling and the eye diagram gets the most height.
    The border between the two sides can be dragged.
    """
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setWidget(controls)
    # Leave room for the vertical scroll bar, which small windows still need.
    scroll.setMinimumWidth(
        controls.minimumSizeHint().width() + scroll.style().pixelMetric(QStyle.PM_ScrollBarExtent) + 4
    )

    results = QWidget()
    results.setMinimumWidth(RESULTS_MIN_WIDTH)
    column = QVBoxLayout(results)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(wave_plot, stretch=2)
    column.addWidget(eye_plot, stretch=3)
    column.addWidget(status_panel)

    splitter = QSplitter(Qt.Horizontal)
    splitter.setChildrenCollapsible(False)
    splitter.addWidget(scroll)
    splitter.addWidget(results)
    splitter.setStretchFactor(0, 0)
    splitter.setStretchFactor(1, 1)
    splitter.setSizes([CONTROLS_WIDTH, 2 * CONTROLS_WIDTH])
    layout = QVBoxLayout(tab)
    layout.addWidget(splitter)


def set_eye_title(plot, title, problem=""):
    """Set the title, with a problem after it in brackets and in red."""
    plot.setTitle(f"{title} ({problem})" if problem else title, color=PROBLEM_COLOR if problem else None)


def add_wave_legend(plot, tx_curve, channel_curve, rx_curve):
    """Name the curves of a waveform plot. The receiver curve is listed only while it is drawn."""
    # A centered title would touch the legend in a narrow window.
    plot.setTitle(plot.plotItem.titleLabel.text, justify="left")
    legend = pg.LegendItem(colCount=3)
    # In the title row, where it cannot cover the curves.
    legend.setParentItem(plot.plotItem)
    legend.anchor(itemPos=(1, 0), parentPos=(1, 0), offset=(-5, 2))
    legend.addItem(tx_curve, "TX")
    legend.addItem(channel_curve, "After channel")

    def update():
        x, _ = rx_curve.getOriginalDataset()
        drawn = x is not None and len(x) > 0
        listed = legend.getLabel(rx_curve) is not None
        if drawn and not listed:
            legend.addItem(rx_curve, "After CTLE")
        elif listed and not drawn:
            legend.removeItem(rx_curve)

    rx_curve.sigPlotChanged.connect(update)
    return legend
