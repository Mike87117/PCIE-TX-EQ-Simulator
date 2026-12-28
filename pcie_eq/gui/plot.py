"""The plot of all windows."""

import pyqtgraph as pg

__all__ = ["Plot"]

# pyqtgraph reserves only 80% of the height of an axis label, so letters such as p would touch the edge below.
_BOTTOM_MARGIN = 4


class Plot(pg.PlotWidget):
    """A plot with enough space for the label below it."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.plotItem.layout.setContentsMargins(1, 1, 1, _BOTTOM_MARGIN)

    def setTitle(self, *args, **kwargs):
        """
        Change the title, and fit the plot into the widget again.

        A long title makes the plot wide. If the widget has become narrow before the title becomes short, the right part
        of the plot would stay outside of it.
        """
        self.plotItem.setTitle(*args, **kwargs)
        if self.plotItem.width() > self.range.width():
            self.plotItem.layout.activate()
            self.plotItem.setGeometry(self.range)
