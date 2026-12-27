"""The DFE view: what the DFE adds to or takes from every sample."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt

__all__ = ["DfePlot", "first_shown_symbol"]

SHOWN_SYMBOLS = 20
_BEFORE_COLOR, _AFTER_COLOR, _MOVE_COLOR, _ERROR_COLOR = "w", (100, 200, 255), (255, 176, 0), (255, 80, 80)
# The columns with all samples, to the right of the waveform. In symbols from its end.
_COLUMNS, _COLUMN_WIDTH, _END = (2.0, 5.0), 2.2, 6.6


def first_shown_symbol(sent, warmup):
    """Start after the warm-up, or shortly before the first change if a pattern has none for a long time."""
    changes = np.flatnonzero(np.diff(sent[warmup:]))
    start = warmup
    if changes.size and changes[0] >= SHOWN_SYMBOLS // 2:
        start += changes[0] - 3
    return int(max(0, min(start, len(sent) - SHOWN_SYMBOLS - 2)))


def _scale(largest):
    """
    Return the end of the voltage axis for the largest voltage, with room for the legend and the decisions.

    It follows the signal, because a lossy channel leaves only a little of it. There are only a few sizes, so that
    the axis rarely changes while a slider is moved.
    """
    needed = max(1.25 * float(largest), 1e-6)
    power = 10.0 ** np.floor(np.log10(needed))
    return next(step * power for step in (1.0, 1.4, 2.0, 3.0, 5.0, 7.0, 10.0) if step * power >= needed * (1 - 1e-9))


class DfePlot:
    """
    Draws into an eye plot, which has other items for its other views.

    On the left, a part of the waveform with each sample before and after the DFE, and a line for the difference.
    On the right, all samples after the warm-up, before and after the DFE.
    """

    def __init__(self, plot, zoom, threshold_count):
        self._plot, self._zoom = plot, zoom
        self.wave = plot.plot(pen=pg.mkPen("g", width=1))
        self.moves = plot.plot(pen=pg.mkPen(_MOVE_COLOR, width=3), connect="pairs")
        self.before = plot.plot(
            pen=None, symbol="o", symbolSize=11, symbolBrush=pg.mkBrush("k"), symbolPen=pg.mkPen(_BEFORE_COLOR, width=2)
        )
        self.after = plot.plot(pen=None, symbol="o", symbolSize=8, symbolPen=None, symbolBrush=pg.mkBrush(_AFTER_COLOR))
        self.all_before = plot.plot(pen=None, symbol="o", symbolSize=4, symbolPen=None, symbolBrush=pg.mkBrush(_BEFORE_COLOR))
        self.all_after = plot.plot(pen=None, symbol="o", symbolSize=4, symbolPen=None, symbolBrush=pg.mkBrush(_AFTER_COLOR))
        self.errors = plot.plot(pen=None, symbol="x", symbolSize=12, symbolPen=None, symbolBrush=pg.mkBrush(_ERROR_COLOR))
        self.thresholds = [
            pg.InfiniteLine(angle=0, pen=pg.mkPen("y", width=2, style=Qt.DashLine)) for _ in range(threshold_count)
        ]
        self.separator = pg.InfiniteLine(angle=90, pen=pg.mkPen((120, 120, 120)))
        self.decided = [pg.TextItem(anchor=(0.5, 0.5)) for _ in range(SHOWN_SYMBOLS)]
        # From the bottom to the top. Short moves would be hidden below the circles.
        self._curves = [self.wave, self.before, self.moves, self.after, self.all_before, self.all_after, self.errors]
        self._others = [*self.thresholds, self.separator, *self.decided]
        for order, item in enumerate(self._curves):
            item.setZValue(order)
        for item in self._others:
            item.setZValue(-1)
            # The range is set in draw(). Texts would otherwise be a part of the automatic one.
            plot.addItem(item, ignoreBounds=True)

        self.errors.setData([0], [0])  # Its color in the legend is wrong until it has had a point.
        self.legend = pg.LegendItem(colCount=5)
        self.legend.setParentItem(plot.plotItem.vb)
        self.legend.anchor(itemPos=(0, 0), parentPos=(0, 0), offset=(5, 0))
        for item, name in (
            (self.wave, "After CTLE"), (self.before, "Before DFE"), (self.moves, "Moved by DFE"),
            (self.after, "After DFE"), (self.errors, "Wrong decision"),
        ):
            self.legend.addItem(item, name)
        self.hide()

    def hide(self):
        self._show(False)
        self._plot.getAxis("bottom").setTicks(None)
        self._plot.showGrid(x=True, y=True)

    def is_visible(self):
        return self.legend.isVisible()

    def _show(self, visible):
        for item in (*self._curves, *self._others, self.legend):
            item.setVisible(visible)

    def draw(self, result, sent, spb, phase, warmup, thresholds, levels):
        """
        Show a simulation result, also if the plot was hidden.

        thresholds: Slicer thresholds, or None if the levels cannot be told apart. No decision is then marked.
        levels: The voltages of the symbols 0, 1, ... in this order.
        """
        before, after, decided = result.dfe_input_samples, result.dfe_corrected_samples, result.dfe_decisions
        self._show(True)
        first = first_shown_symbol(sent, warmup)
        # A late sampling phase leaves no sample for the last symbol.
        index = np.arange(first, min(first + SHOWN_SYMBOLS, len(after)))
        time = index + phase / spb
        end = first + SHOWN_SYMBOLS + 1

        wave = result.ctle_wave[first * spb:end * spb]
        self.wave.setData(first + np.arange(len(wave)) / spb, wave)
        self.before.setData(time, before[index])
        self.after.setData(time, after[index])
        self.moves.setData(np.repeat(time, 2), np.column_stack([before[index], after[index]]).ravel())

        every = np.arange(warmup, len(after))
        # Spread evenly, and in the same way every time, so that the points only move up and down.
        spread = _COLUMN_WIDTH * ((every * 0.618034) % 1.0 - 0.5)
        columns = [end + column for column in _COLUMNS]
        self.all_before.setData(columns[0] + spread, before[every])
        self.all_after.setData(columns[1] + spread, after[every])

        wrong = ~np.isclose(decided, sent[:len(decided)])
        if thresholds is None:
            wrong[:] = False
        self.errors.setData(
            np.concatenate([time[wrong[index]], columns[1] + spread[wrong[every]]]),
            np.concatenate([after[index[wrong[index]]], after[every[wrong[every]]]]),
        )
        for line in self.thresholds:
            line.setVisible(thresholds is not None)
        for line, value in zip(self.thresholds, () if thresholds is None else thresholds):
            line.setValue(value)
        self.separator.setValue(end)

        ymax = _scale(max(np.max(np.abs(values), initial=0.0) for values in (wave, before[every], after[every])))
        numbers = np.argmin(np.abs(np.subtract.outer(decided[index], levels)), axis=1)
        for position, item in enumerate(self.decided):
            item.setVisible(position < len(index))
            if position < len(index):
                item.setText(str(numbers[position]), color=_ERROR_COLOR if wrong[index[position]] else "w")
                item.setPos(time[position], -0.93 * ymax)

        ticks = [(symbol, str(symbol)) for symbol in range(first, end, 2)]
        self._plot.getAxis("bottom").setTicks([[*ticks, (columns[0], "All before"), (columns[1], "All after")]])
        # More horizontal lines would hide the thresholds of PAM4.
        self._plot.showGrid(x=True, y=len(self.thresholds) == 1)
        # A sample at the start of its symbol would otherwise be cut off.
        self._zoom.show("dfe", (first - 0.5, end + _END), (-ymax, ymax), x_padding=0)
