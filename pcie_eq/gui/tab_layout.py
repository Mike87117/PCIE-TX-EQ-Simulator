"""Arrangement of plots, status panel, and controls shared by the NRZ and PAM4 tabs."""

import pyqtgraph as pg
from PyQt5.QtCore import QEvent, QSize, Qt, QTimer
from PyQt5.QtWidgets import (
    QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QSplitter, QStyle, QVBoxLayout, QWIDGETSIZE_MAX, QWidget,
)

__all__ = ["CHANNEL_COLOR", "add_wave_legend", "arrange_chain_tab", "arrange_tab", "make_compact", "set_eye_title"]

CONTROLS_WIDTH = 440
# As in the channel chart. White would look like the transmitter, above all with noise.
CHANNEL_COLOR = (50, 150, 255)
PROBLEM_COLOR = "#ff8a80"
# Room for the longest status text in its smallest size. The controls give way first.
RESULTS_MIN_WIDTH = 571
_SPACING = 8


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


class StageArea(QScrollArea):
    """
    The controls of the selected and the pinned stages next to each other, and the chart in the rest of the row.

    column: The widgets below it in the left column. A single stage is as wide as they are.
    """

    def __init__(self, chain, chart, column):
        super().__init__()
        self._chain, self._chart, self._column = chain, chart, column
        self._height = 0  # Until fit() was called.
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_SPACING)
        for panel in chain.panels.values():
            row.addWidget(panel)
        row.addWidget(chart, stretch=1)
        self.setWidget(content)
        column[0].installEventFilter(self)
        chain.panels_changed.connect(self._share_width)
        # The panel gets its place only after the layout has noticed that it is visible.
        chain.stage_selected.connect(lambda _key: QTimer.singleShot(0, self._show_selected))

    def fit(self):
        """Make room for the largest stage, so that nothing moves when another one is selected."""
        hints = [panel.minimumSizeHint() for panel in self._chain.panels.values()]
        width = max(hint.width() for hint in hints)
        for widget in self._column:
            widget.setMinimumWidth(width)
        # Some rows are shown only with some settings. There is a little more room for them.
        self._height = max(hint.height() for hint in hints) + 14
        self.setMinimumSize(width + _SPACING + self._chart.minimumWidth(), 120)
        self.updateGeometry()
        self._share_width()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self._share_width()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._share_width()

    def _share_width(self):
        """Pinned stages are only as wide as they need to be. The chart is hidden if they leave no room for it."""
        panels = [panel for panel in self._chain.panels.values() if panel.isVisibleTo(self.widget())]
        if len(panels) == 1:
            panels[0].setFixedWidth(max(self._column[0].width(), self._column[0].minimumWidth()))
            self._chart.show()
            return
        needed = 0
        for panel in panels:
            panel.setMinimumWidth(0)
            panel.setMaximumWidth(QWIDGETSIZE_MAX)
            needed += panel.minimumSizeHint().width() + _SPACING
        self._chart.setVisible(needed + self._chart.minimumWidth() <= self.width())

    def _show_selected(self):
        """With several pinned stages, the selected one may be outside of the visible part."""
        self.ensureWidgetVisible(self._chain.panels[self._chain.selected()], 0, 0)

    def sizeHint(self):
        return QSize(super().sizeHint().width(), self._height)


def _row(left, right, *stretches):
    row = QHBoxLayout()
    row.setSpacing(_SPACING)
    row.addWidget(left, stretch=stretches[0])
    row.addWidget(right, stretch=stretches[1])
    return row


def arrange_chain_tab(tab, chain, chart, headers, plots, link_panel):
    """
    Put the signal chain at the top, then the controls and the results in one row, and below it the two plots.

    The upper row has the controls of the selected stage, the chart of what it does, and the panel of the whole link.
    headers, plots: Of the left and of the right column of the lower part.

    Return the area of the stages. Call its fit() after all controls were added.
    """
    area = StageArea(chain, chart, (headers[0], plots[0]))
    plots[1].setMinimumWidth(RESULTS_MIN_WIDTH)
    for plot in plots:
        plot.setMinimumHeight(150)
    layout = QVBoxLayout(tab)
    layout.setSpacing(_SPACING)
    layout.addWidget(chain)
    layout.addLayout(_row(area, link_panel, 3, 1))
    layout.addLayout(_row(*headers, 2, 3))
    layout.addLayout(_row(*plots, 2, 3), stretch=1)
    return area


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
