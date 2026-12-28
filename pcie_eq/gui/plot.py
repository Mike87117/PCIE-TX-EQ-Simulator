"""The plot of all windows."""

import pyqtgraph as pg

__all__ = ["Plot"]

# pyqtgraph reserves only 80% of the height of an axis label, so letters such as p would touch the edge below.
_BOTTOM_MARGIN = 4


class Plot(pg.PlotWidget):
    """A plot with enough space for the label below it, and with a title that never makes it wider than the widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.plotItem.layout.setContentsMargins(1, 1, 1, _BOTTOM_MARGIN)
        self.plotItem.titleLabel.geometryChanged.connect(self._fit_title)
        self._fit_title()

    def setTitle(self, *args, **kwargs):
        self.plotItem.setTitle(*args, **kwargs)
        self._fit_title()

    def _fit_title(self):
        """
        Let a long title extend over the axes.

        It would otherwise make the plot wider than the widget, which would cut off the right part of the plot.
        """
        label = self.plotItem.titleLabel
        label.setMinimumWidth(0)
        text = label.mapRectToParent(label.item.mapRectToParent(label.item.boundingRect()))
        if text.right() > self.plotItem.width():
            label.item.moveBy(max(self.plotItem.width() - text.right(), -text.left()), 0)
