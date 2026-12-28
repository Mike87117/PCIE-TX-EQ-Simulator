"""A plot next to the controls of the NRZ tab. It shows what the selected stage does to the signal."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QSizePolicy, QWidget

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.tab_layout import CHANNEL_COLOR
from pcie_eq.help_texts import STAGE_PLOT_TIP
from pcie_eq.stage_view import FIRST_UI, LAST_UI, take_stage_view

__all__ = ["StageChart"]

# In less space the plot would be all title and axes.
_MIN_WIDTH, _MIN_HEIGHT = 240, 90
_MIN_LABEL_HEIGHT = 130  # Below it, the curves need the space of the axis label more.
_GRAY, _WHITE, _GREEN, _BLUE_DOT, _ORANGE = (170, 170, 170), (255, 255, 255), (0, 255, 0), (100, 200, 255), (255, 165, 0)
# Of the signal before and after each stage, as in the waveform plot.
_COLORS = {
    "tx": (_GRAY, CHANNEL_COLOR), "channel": (_WHITE, CHANNEL_COLOR), "noise": (_WHITE, (*CHANNEL_COLOR, 120)),
    "ctle": (CHANNEL_COLOR, _GREEN), "dfe": (_GREEN, _BLUE_DOT),
}


class StageChart(QWidget):
    """It takes the space that is left over. The plot is hidden if the space is too low."""

    def __init__(self, stage):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumWidth(_MIN_WIDTH)
        self._stage, self._shown = stage, None
        self.view = None
        # Not in a layout, which would ask for the height of the plot.
        self.plot = Plot(self, title=" ")
        self.plot.showGrid(x=True, y=True)
        self.plot.hideButtons()
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.plot.setLabel("bottom", "UI")
        self.plot.getAxis("bottom").setTicks([[(ui, str(ui)) for ui in range(FIRST_UI, LAST_UI + 1)]])
        self.plot.hide()
        set_tip(self.plot, STAGE_PLOT_TIP)
        self.before_curve, self.after_curve = self.plot.plot(), self.plot.plot()
        self.move_curve = self.plot.plot(pen=pg.mkPen(_ORANGE, width=3), connect="pairs")
        self.before_dots = self.plot.plot(pen=None, symbol="o", symbolSize=9, symbolBrush=None, symbolPen=pg.mkPen("w", width=2))
        self.after_dots = self.plot.plot(pen=None, symbol="o", symbolSize=7, symbolPen=None)
        # In the title row, where it cannot cover the curves of a low plot.
        self._legend = pg.LegendItem(colCount=2, labelTextSize="9pt")
        self._legend.setParentItem(self.plot.plotItem)
        self._legend.anchor(itemPos=(1, 0), parentPos=(1, 0), offset=(-2, 0))

    def show_settings(self, config, units):
        """Follow the settings of the tab."""
        self._shown = config, units
        self._draw()

    def select(self, stage):
        self._stage = stage
        self._draw()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.plot.setGeometry(self.rect())
        self.plot.getAxis("bottom").showLabel(self.height() >= _MIN_LABEL_HEIGHT)
        is_large_enough = self.height() >= _MIN_HEIGHT
        if is_large_enough == self.plot.isHidden():
            self.plot.setVisible(is_large_enough)
            self._draw()

    def _draw(self):
        if self._shown is None or self.plot.isHidden():
            return
        config, units = self._shown
        self.view = view = take_stage_view(self._stage, config)
        before_color, after_color = _COLORS[self._stage]
        is_dfe = view.before_dots is not None
        self.before_curve.setPen(pg.mkPen(before_color, width=2, style=Qt.SolidLine if is_dfe else Qt.DashLine))
        self.before_curve.setZValue(1 if self._stage == "noise" else 0)  # It would be hidden behind the many others.
        self.after_curve.setPen(pg.mkPen(after_color, width=1 if self._stage == "noise" else 2))
        self.before_curve.setData(*view.before[1:])
        self.after_curve.setData(*(([], []) if is_dfe else view.after[1:]))
        self.after_dots.setSymbolBrush(after_color)
        self.after_dots.setData(*(view.after_dots or ([], [])))
        self.before_dots.setData(*(view.before_dots or ([], [])))
        if is_dfe:
            (time, before), after = view.before_dots, view.after_dots[1]
            self.move_curve.setData(np.repeat(time, 2), np.column_stack([before, after]).ravel(), connect="pairs")
        else:
            self.move_curve.setData([], [])
        self._legend.clear()
        self._legend.addItem(self.before_dots if is_dfe else self.before_curve, view.before[0])
        self._legend.addItem(self.after_dots if is_dfe else self.after_curve, view.after[0])
        self.plot.setTitle(view.title, justify="left")
        units.show_on(self.plot)
        low = min(np.nanmin(view.before[2]), np.nanmin(view.after[2]))
        high = max(np.nanmax(view.before[2]), np.nanmax(view.after[2]))
        margin = 0.08 * max(high - low, 1e-3)
        self.plot.setXRange(-1.5, view.end + 0.5, padding=0)
        self.plot.setYRange(low - margin, high + margin, padding=0)
