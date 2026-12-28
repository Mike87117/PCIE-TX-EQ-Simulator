"""The large plots of the overview: why the eye closes, and the eye that the receiver sees."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal

from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.plot import Plot
from pcie_eq.stage_eyes import pick_range
from pcie_eq.stage_view import FIRST_UI, LAST_UI, take_stage_view
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = ["MARKED_COLOR", "CauseChart", "ContourFinder", "OpeningMarks", "PlotNames"]

_BAR_WIDTH = 0.34
MARKED_COLOR = (255, 130, 215)
_LEFT, _NEEDED = (255, 213, 74), (255, 255, 255)
_OWN, _OTHER, _REMOVED = (216, 221, 227), (255, 107, 96), (255, 165, 0)
_DELAY_MS, _POLL_MS = 150, 20
# As for the statistical window: no Qt object may be used in this thread.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="eye-contour")


class PlotNames(pg.LegendItem):
    """Says in the plot what its colors mean, in the current language."""

    def __init__(self, plot, corner, texts, names, columns=1):
        """texts: {key: name}. names: (key, pen, or the item itself whose look is shown)"""
        super().__init__(colCount=columns, brush=pg.mkBrush(0, 0, 0, 170), verSpacing=-6)
        self.setParentItem(plot.getViewBox())
        self.anchor(itemPos=corner, parentPos=corner, offset=(-4 if corner[0] else 4, 4))
        self.setZValue(10)
        self._samples = {
            name: look if isinstance(look, pg.PlotDataItem) else pg.PlotDataItem(pen=look) for name, look in names
        }
        self._texts, self._shown, self._drawn = texts, None, None
        self.show_names(self._samples)

    def show_names(self, names=None):
        """names: The keys to show, or None for the present ones in the current language."""
        self._shown = list(names) if names is not None else self._shown
        texts = [(name, translate(self._texts[name])) for name in self._shown]
        if texts != self._drawn:
            self._drawn = texts
            self.clear()
            for name, text in texts:
                self.addItem(self._samples[name], text)


class CauseChart(Plot):
    """One symbol at the decision, and what is left of it in the symbols before and after it. texts: Of the tab."""

    def __init__(self, texts):
        super().__init__(title=" ")
        self._title = texts.cause_title
        self.setMouseEnabled(x=False, y=False)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.showGrid(x=False, y=True)
        self.getAxis("left").enableAutoSIPrefix(False)
        self.setLabel("bottom", texts.symbol)
        self.getAxis("bottom").setTicks([[(bit, f"{bit:+d}" if bit else "0") for bit in range(FIRST_UI, LAST_UI + 1)]])
        self.addItem(pg.InfiniteLine(pos=0.0, angle=0, pen=pg.mkPen((120, 120, 120))))
        self.curve = self.plot(pen=pg.mkPen(width=2))
        self.own_bar, self.other_bars, self.removed_bars = (
            pg.BarGraphItem(x=[], height=[], width=_BAR_WIDTH, brush=brush, pen=pen) for brush, pen in (
                (_OWN, None), (_OTHER, None), (None, pg.mkPen(_REMOVED, width=2, style=Qt.DotLine)),
            )
        )
        for bars in (self.own_bar, self.other_bars, self.removed_bars):
            self.addItem(bars)
        self._end = None
        self.other = np.array([])  # The heights of the red bars, for tests.
        set_tip(self, texts.cause_tip)
        self._names = PlotNames(self, (1, 0), texts.plot_names, (
            ("own", pg.mkPen(_OWN, width=8)), ("other", pg.mkPen(_OTHER, width=8)),
            ("removed", pg.mkPen(_REMOVED, width=2, style=Qt.DotLine)),
        ))
        self._has_removed = None
        self.show_title()

    def show_title(self):
        self.setTitle(translate(self._title))
        self._names.show_names()

    def show_settings(self, config, phase, color, units):
        """color: Of the signal after the last stage in use before the DFE. phase: The sample that decides."""
        view = take_stage_view("dfe", config, phase)
        self.curve.setPen(pg.mkPen(color, width=2))
        self.curve.setData(*view.before[1:])
        (bits, before), after = view.before_dots, view.after_dots[1]
        is_own, is_changed = np.abs(bits) < 0.5, before != after
        self.other = after[~is_own]
        self.own_bar.setOpts(x=bits[is_own], height=after[is_own])
        self.other_bars.setOpts(x=bits[~is_own], height=after[~is_own])
        self.removed_bars.setOpts(x=bits[is_changed], height=before[is_changed])
        if self._has_removed != is_changed.any():
            self._has_removed = is_changed.any()
            self._names.show_names(("own", "other", "removed") if self._has_removed else ("own", "other"))
        high = max(np.max(view.before[2]), after.max())
        low = min(np.min(view.before[2]), after.min(), 0.0)
        self._end = pick_range(high, self._end)
        units.show_on(self)
        self.setXRange(-1.6, LAST_UI - 0.4, padding=0)  # Always the same, so that nothing seems to move.
        self.setYRange(min(1.1 * low, -0.06 * self._end), 1.03 * self._end, padding=0)


class OpeningMarks:
    """
    What is drawn over the eyes: the height that is left at the target error rate, the needed one, and the trace of one
    symbol. names: PLOT_NAMES of the tab.
    """

    def __init__(self, plot, names):
        self.contour = plot.plot(pen=pg.mkPen(_LEFT, width=2), connect="finite")
        self.needed = plot.plot(pen=pg.mkPen(_NEEDED, width=2), connect="pairs")
        self.left = plot.plot(pen=pg.mkPen(_LEFT, width=4), connect="pairs")
        self.marked = plot.plot(pen=pg.mkPen(MARKED_COLOR, width=3), connect="finite")
        for item in (self.marked, self.contour, self.needed, self.left):
            item.setZValue(5)
        self._names = PlotNames(plot, (0, 0), names, (
            ("marked", pg.mkPen(MARKED_COLOR, width=3)), ("left", pg.mkPen(_LEFT, width=4)), ("needed", pg.mkPen(_NEEDED, width=2)),
        ))
        self.show_names = self._names.show_names

    def hide_opening(self, has_marked):
        """For a stage whose eye is not measured. has_marked: whether the left plot marks a bit."""
        for item in (self.contour, self.needed, self.left):
            item.setData([], [])
        self.show_names(["marked"] if has_marked else [])

    def show_openings(self, openings, needed, has_marked):
        """openings: From the lowest to the highest eye."""
        self.show_names([*(["marked"] if has_marked else []), "left", *(["needed"] if needed > 0.0 else [])])
        left = [voltage for opening in openings if opening.height > 0.0 for voltage in opening.voltages]
        self.left.setData([1.0] * len(left), left)
        ends = []
        for opening in openings if needed > 0.0 else ():
            middle = sum(opening.voltages) / 2 if opening.height > 0.0 else opening.threshold
            ends += [middle - needed / 2] * 2 + [middle + needed / 2] * 2
        self.needed.setData([0.95, 1.05] * (len(ends) // 2), ends)

    def show_contour(self, times, voltages):
        self.contour.setData(times, voltages, connect="finite")

    def hide_contour(self):
        self.contour.setData([], [])


class ContourFinder(QObject):
    """Calculates the borders of the eyes at the target error rate in the background, after the settings have stayed the same."""

    found = pyqtSignal(object, object)  # Times with the sample at 1 UI, and voltages.

    def __init__(self, parent):
        super().__init__(parent)
        self._wanted = self._job = self._job_inputs = None
        self._delay, self._poll = QTimer(self), QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(_DELAY_MS)
        self._delay.timeout.connect(self._start)
        self._poll.setInterval(_POLL_MS)
        self._poll.timeout.connect(self._check)

    def request(self, config, stage, target, phase):
        """Find the borders soon. An earlier request that is not finished is given up."""
        self._wanted = config, stage, target, phase
        self._delay.start()

    def cancel(self):
        self._delay.stop()
        self._wanted = None

    def is_busy(self):
        return self._delay.isActive() or self._job is not None

    def _start(self):
        if self._job is None and self._wanted is not None:
            self._job_inputs = self._wanted
            self._job = _WORKER.submit(_find_contour, *self._job_inputs)
            self._poll.start()

    def _check(self):
        if not self._job.done():
            return
        self._poll.stop()
        job, self._job = self._job, None
        if self._job_inputs is not self._wanted:
            if not self._delay.isActive():
                self._start()
        elif job.exception() is None:
            self.found.emit(*job.result())


def _find_contour(config, stage, target, phase):
    eye = calculate_statistical_eye(config, stage, phase)
    borders = [eye.contour(index, target) for index in range(len(eye.errors))]
    # A gap separates the eyes.
    times, voltages = (np.concatenate([np.append(border[axis], np.nan) for border in borders]) for axis in (0, 1))
    return times + 1.0, voltages
