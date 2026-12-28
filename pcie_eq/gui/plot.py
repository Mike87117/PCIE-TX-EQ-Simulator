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
