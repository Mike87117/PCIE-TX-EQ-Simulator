"""Plot ranges that follow the data until the user zooms, and then keep the user's zoom."""

import numpy as np
from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtWidgets import QPushButton

from pcie_eq.gui.help_language import set_tip

__all__ = ["PlotZoom"]

_MARGIN = 4


class PlotZoom(QObject):
    """
    Sets the range of one plot, and offers a Reset Zoom button while the user's zoom is kept.

    A plot can show different kinds of content, for example an eye or DFE samples. Their
    axes have different meanings, so each kind keeps its own zoom.
    """

    def __init__(self, plot):
        super().__init__(plot)
        self._plot = plot
        self._zooms = {}
        self._kind = self._default = self._shown = None
        self._is_setting = False
        self.button = QPushButton("Reset Zoom", plot)
        set_tip(self.button, "Return to the automatic range")
        self.button.hide()
        self.button.clicked.connect(self.reset)
        for side in ("left", "bottom"):
            # A zoomed axis would otherwise count in thousandths and show 500 for 0.5.
            plot.getAxis(side).enableAutoSIPrefix(False)
        plot.installEventFilter(self)
        plot.sigRangeChanged.connect(self._update_button)
        # Both would otherwise leave a range that no longer follows the data.
        plot.plotItem.vb.menu.viewAll.triggered.connect(self.reset)
        plot.plotItem.autoBtn.clicked.connect(self.reset)

    def show(self, kind, x_range, y_range, x_padding=None, y_padding=None):
        """Use the ranges, unless the user has zoomed into this kind of content."""
        self._remember_zoom()
        kind_changed = kind != self._kind
        self._kind, self._default = kind, (x_range, y_range, x_padding, y_padding)
        zoom = self._zooms.get(kind)
        if zoom is not None and not kind_changed:
            return
        self._is_setting = True
        try:
            if zoom is None:
                self._plot.setXRange(*x_range, padding=x_padding)
                self._plot.setYRange(*y_range, padding=y_padding)
                self._shown = self._plot.viewRange()
            else:
                self._plot.setRange(xRange=zoom[0], yRange=zoom[1], padding=0)
        finally:
            self._is_setting = False
        self._update_button()

    def reset(self):
        """Forget the user's zoom."""
        self._zooms.clear()
        self._shown = None
        if self._default is not None:
            self.show(self._kind, *self._default)

    def is_zoomed(self):
        if self._kind in self._zooms:
            return True
        return self._shown is not None and not np.allclose(self._plot.viewRange(), self._shown)

    def _remember_zoom(self):
        if self.is_zoomed():
            self._zooms[self._kind] = self._plot.viewRange()

    def _update_button(self):
        if not self._is_setting:
            self.button.setVisible(self.is_zoomed())

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.Show):
            self.button.adjustSize()
            self.button.move(_MARGIN, watched.height() - self.button.height() - _MARGIN)
        return False
