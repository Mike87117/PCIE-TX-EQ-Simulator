"""Arrangement of plots, status panel, and controls shared by the NRZ and PAM4 tabs."""

import pyqtgraph as pg
from PyQt5.QtCore import QSize, Qt, QTimer
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QSplitter, QStyle, QVBoxLayout, QWidget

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
    """The controls of the selected and the pinned stages below each other."""

    def __init__(self, chain):
        super().__init__()
        self._chain = chain
        self._height = 0  # Until fit() was called.
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.setMinimumHeight(120)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(_SPACING)
        for panel in chain.panels.values():
            column.addWidget(panel)
        self.setWidget(content)
        chain.panels_changed.connect(self.updateGeometry)
        # The panel gets its place only after the layout has noticed that it is visible.
        chain.stage_selected.connect(lambda _key: QTimer.singleShot(0, self._show_selected))

    def fit(self):
        """Make room for the largest stage, so that nothing moves when another one is selected. Return the width."""
        hints = [panel.minimumSizeHint() for panel in self._chain.panels.values()]
        self._height = max(hint.height() for hint in hints)
        self.updateGeometry()
        return max(hint.width() for hint in hints)

    def _show_selected(self):
        """With several pinned stages, the selected one may be outside of the visible part."""
        self.ensureWidgetVisible(self._chain.panels[self._chain.selected()], 0, 0)

    def sizeHint(self):
        shown = [panel for panel in self._chain.panels.values() if panel.isVisibleTo(self.widget())]
        needed = sum(panel.minimumSizeHint().height() + _SPACING for panel in shown) - _SPACING
        return QSize(super().sizeHint().width(), max(self._height, needed))


class ChainColumn(QWidget):
    """
    The left column, from top to bottom: what to set, what the stage does to one bit, and what comes out of the link.

    The chart takes the space that is left. The width is the same for every stage and every size of the window.
    """

    def __init__(self, chain, chart, link_panel):
        super().__init__()
        self.stages, self._link_panel = StageArea(chain), link_panel
        link_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(_SPACING)
        column.addWidget(self.stages)
        column.addWidget(chart, stretch=1)
        column.addWidget(link_panel)

    def fit(self):
        """Call this after all controls were added."""
        # Leave room for the scroll bar, which several pinned stages can need.
        needed = self.stages.fit() + self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        self.setFixedWidth(max(CONTROLS_WIDTH, needed, self._link_panel.minimumSizeHint().width()))


def arrange_chain_tab(tab, chain, chart, header, plots, link_panel):
    """
    Put the signal chain at the top, below it the controls and the results on the left, and the plots on the right.

    header: Above the plots. plots: From top to bottom, the first one is the largest.

    Return the left column. Call its fit() after all controls were added.
    """
    left = ChainColumn(chain, chart, link_panel)
    right = QVBoxLayout()
    right.setSpacing(_SPACING)
    right.addWidget(header)
    for plot, stretch in zip(plots, (3, 2)):
        plot.setMinimumSize(RESULTS_MIN_WIDTH, 150)
        right.addWidget(plot, stretch=stretch)
    columns = QHBoxLayout()
    columns.setSpacing(_SPACING)
    columns.addWidget(left)
    columns.addLayout(right, stretch=1)
    layout = QVBoxLayout(tab)
    layout.setSpacing(_SPACING)
    layout.addWidget(chain)
    layout.addLayout(columns, stretch=1)
    return left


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
