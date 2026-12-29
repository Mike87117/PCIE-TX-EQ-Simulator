"""The large plots of the overview: why the eye closes, and the eye that the receiver sees."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal
from pyqtgraph.graphicsItems.LegendItem import ItemSample

from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.plot import Plot
from pcie_eq.rare_view import find_rare_area, sharp_contour
from pcie_eq.stage_eyes import pick_range
from pcie_eq.stage_view import FIRST_UI, LAST_UI, take_stage_view
from pcie_eq.statistical_eye import calculate_statistical_eye

__all__ = ["MARKED_COLOR", "CauseChart", "ContourFinder", "OpeningMarks", "PlotNames"]

_BAR_WIDTH = 0.34
MARKED_COLOR = (255, 130, 215)
_LEFT, _NEEDED = (255, 213, 74), (255, 255, 255)
_OWN, _OTHER, _REMOVED = (216, 221, 227), (255, 107, 96), (255, 165, 0)
# How strong the color of the rare bits is next to the opening, and where the shown bits begin. Weaker than the traces.
_RARE_ALPHA = 30, 135
# The names above a plot, in pixels.
_SAMPLE_WIDTH, _NAME_GAP, _LINE_HEIGHT, _NAMES_MARGIN = 28, 14, 17, 10
_EYE_NAMES = ("traces", "rare", "left", "needed", "marked")
_DELAY_MS, _POLL_MS = 150, 20
# As for the statistical window: no Qt object may be used in this thread.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="eye-contour")


class _Sample(ItemSample):
    """The look of an item beside its name. A thick line extends beyond the usual area, and would leave its ends behind."""

    def boundingRect(self):
        return super().boundingRect().adjusted(-8, 0, 8, 0)

    def mouseClickEvent(self, event):
        """Do not hide the item."""


class PlotNames(pg.GraphicsWidget):
    """
    Says between the title and the plot what its colors mean, in the current language.

    The names are in one line, which continues below where the plot is too narrow.
    """

    def __init__(self, plot, texts, names):
        """texts: {key: name}. names: (key, pen, or the item itself whose look is shown)"""
        super().__init__()
        self._plot, self._texts = plot, texts
        self._entries = {}
        for name, look in names:
            sample = _Sample(look if isinstance(look, pg.PlotDataItem) else pg.PlotDataItem(pen=look))
            label = pg.LabelItem(justify="left", size="9pt")
            for item in (sample, label):
                item.setParentItem(self)
            self._entries[name] = sample, label
        self._shown, self._possible, self._written, self._widths = list(self._entries), set(), None, {}
        self._others, self._own_height, self._height = (), 0, None
        self.setParentItem(plot.plotItem)
        plot.plotItem.geometryChanged.connect(self._arrange)
        plot.getViewBox().geometryChanged.connect(self._place)
        self.show_names()

    @property
    def items(self):
        """The (sample, label) of each shown name."""
        return [self._entries[name] for name in self._shown]

    @property
    def shown(self):
        return list(self._shown)

    @staticmethod
    def align(*all_names):
        """Reserve the same height in plots beside each other, so that their axes stay at the same height."""
        for names in all_names:
            names._others = [other for other in all_names if other is not names]

    def show_names(self, names=None, possible=None):
        """
        names: The keys to show, or None for the present ones in the current language.
        possible: Keys that may soon be shown too. They get their space now, so that the plot does not jump later.
        """
        if names is not None:
            self._shown, self._possible = list(names), set(possible or ())
        texts = {name: translate(self._texts[name]) for name in self._entries}
        if texts != self._written:
            self._written = texts
            for name, (_, label) in self._entries.items():
                label.setText(texts[name])
                self._widths[name] = _SAMPLE_WIDTH + label.itemRect().width() + _NAME_GAP
        for name, items in self._entries.items():
            for item in items:
                item.setVisible(name in self._shown)
                item.update()  # The look may have changed.
        self._arrange()

    def _lines(self, names):
        """Return {name: (left, line)}, and the number of lines."""
        left, line, places = 0.0, 0, {}
        for name in names:
            if left > 0.0 and left + self._widths[name] - _NAME_GAP > self._plot.plotItem.width() - 2 * _NAMES_MARGIN:
                left, line = 0.0, line + 1
            places[name] = left, line
            left += self._widths[name]
        return places, line + 1

    def _arrange(self):
        places, _ = self._lines(self._shown)
        for name, (left, line) in places.items():
            sample, label = self._entries[name]
            sample.setPos(left, line * _LINE_HEIGHT)
            label.setPos(left + _SAMPLE_WIDTH, line * _LINE_HEIGHT)
        reserved = [name for name in self._entries if name in self._possible or name in self._shown]
        self._own_height = self._lines(reserved)[1] * _LINE_HEIGHT + 6
        for names in (self, *self._others):
            names._reserve()

    def _reserve(self):
        height = max(names._own_height for names in (self, *self._others) if names is self or not names._plot.isHidden())
        if height != self._height:
            self._height = height
            # The row of the axis at the top, which is not shown.
            self._plot.plotItem.layout.setRowFixedHeight(1, height)
        self._place()

    def _place(self):
        self.setPos(_NAMES_MARGIN, self._plot.getViewBox().geometry().top() - (self._height or 0))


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
        self.names = PlotNames(self, texts.plot_names, (
            ("own", pg.mkPen(_OWN, width=8)), ("other", pg.mkPen(_OTHER, width=8)),
            ("removed", pg.mkPen(_REMOVED, width=2, style=Qt.DotLine)),
        ))
        self._has_removed = None
        self.show_title()

    def show_title(self):
        self.setTitle(translate(self._title))
        self.names.show_names()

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
            self.names.show_names(("own", "other", "removed") if self._has_removed else ("own", "other"))
        high = max(np.max(view.before[2]), after.max())
        low = min(np.min(view.before[2]), after.min(), 0.0)
        self._end = pick_range(high, self._end)
        units.show_on(self)
        self.setXRange(-1.6, LAST_UI - 0.4, padding=0)  # Always the same, so that nothing seems to move.
        self.setYRange(min(1.1 * low, -0.06 * self._end), 1.03 * self._end, padding=0)


class OpeningMarks:
    """
    What is drawn over the eyes: where only rare symbols get, the opening that is left at the target error rate, the needed
    height, and the trace of one symbol. names: PLOT_NAMES of the tab.
    """

    def __init__(self, plot, names):
        self.rare = pg.ImageItem()
        self.rare.setZValue(-20)  # Behind the traces, also those of the Density Eye.
        plot.addItem(self.rare, ignoreBounds=True)
        self._color = None
        self.contour = plot.plot(pen=pg.mkPen(_LEFT, width=2), connect="finite")
        self.needed = plot.plot(pen=pg.mkPen(_NEEDED, width=2), connect="pairs")
        self.left = plot.plot(pen=pg.mkPen(_LEFT, width=4), connect="pairs")
        self.marked = plot.plot(pen=pg.mkPen(MARKED_COLOR, width=3), connect="finite")
        for item in (self.marked, self.contour, self.needed, self.left):
            item.setZValue(5)
        self._traces_look, self._rare_look = pg.PlotDataItem(pen="w"), pg.PlotDataItem(pen="w")
        self.names = PlotNames(plot, names, (
            ("traces", self._traces_look), ("rare", self._rare_look), ("left", pg.mkPen(_LEFT, width=4)),
            ("needed", pg.mkPen(_NEEDED, width=2)), ("marked", pg.mkPen(MARKED_COLOR, width=3)),
        ))
        self._is_seen = dict.fromkeys(_EYE_NAMES, True)

    def hide_opening(self, has_marked):
        """For a stage whose eye is not measured. has_marked: whether the left plot marks a bit."""
        self.hide_contour()
        for item in (self.contour, self.needed, self.left):
            item.setData([], [])
        self.show_names(dict.fromkeys(_EYE_NAMES, False) | {"marked": has_marked})

    def show_names(self, is_seen=None):
        """is_seen: {key: whether it is visible}, or None for the present names in the current language."""
        self._is_seen = is_seen or self._is_seen
        self.names.show_names([name for name in _EYE_NAMES if self._is_seen[name]], _EYE_NAMES)

    def show_openings(self, openings, needed, has_marked, color, shown_rate):
        """openings: From the lowest to the highest eye. color: Of the traces. shown_rate: 1 divided by their number."""
        if color != self._color:
            self._color = color
            self._traces_look.setPen(pg.mkPen(color, width=1))
            self._rare_look.setPen(pg.mkPen((*color, 110), width=8))
            alphas = np.linspace(*_RARE_ALPHA, 256)[:, None]
            self.rare.setLookupTable(np.hstack([np.tile(color, (256, 1)), alphas]).astype(np.uint8))
        self.show_names({
            "traces": True, "rare": any(opening.error_rate <= shown_rate for opening in openings), "marked": has_marked,
            "left": any(opening.height > 0.0 for opening in openings), "needed": needed > 0.0,
        })
        left = [voltage for opening in openings if opening.height > 0.0 for voltage in opening.voltages]
        self.left.setData([1.0] * len(left), left)
        ends = []
        for opening in openings if needed > 0.0 else ():
            middle = sum(opening.voltages) / 2 if opening.height > 0.0 else opening.threshold
            ends += [middle - needed / 2] * 2 + [middle + needed / 2] * 2
        self.needed.setData([0.95, 1.05] * (len(ends) // 2), ends)

    def show_contour(self, times, voltages, area):
        """area: The RareArea, or None."""
        self.contour.setData(times, voltages, connect="finite")
        self.rare.setVisible(area is not None)
        if area is not None:
            self.rare.setImage(area.levels, autoLevels=False, levels=(0.0, 1.0))
            (start, end), (low, high) = area.time_range, area.voltage_range
            self.rare.setRect(start + 1.0, low, end - start, high - low)
        # The eye can be open only beside the sampling point.
        has_border = bool(np.isfinite(times).any())
        self.show_names({**self._is_seen, "rare": area is not None, "left": has_border or self._is_seen["left"]})

    def hide_contour(self):
        self.contour.setData([], [])
        self.rare.hide()


class ContourFinder(QObject):
    """Calculates the borders of the eyes at the target error rate in the background, after the settings have stayed the same."""

    found = pyqtSignal(object, object, object)  # Times with the sample at 1 UI, voltages, and the RareArea or None.

    def __init__(self, parent):
        super().__init__(parent)
        self._wanted = self._job = self._job_inputs = None
        self._delay, self._poll = QTimer(self), QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(_DELAY_MS)
        self._delay.timeout.connect(self._start)
        self._poll.setInterval(_POLL_MS)
        self._poll.timeout.connect(self._check)

    def request(self, config, stage, target, phase, shown_rate):
        """Find the borders soon. An earlier request that is not finished is given up."""
        self._wanted = config, stage, target, phase, shown_rate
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


def _find_contour(config, stage, target, phase, shown_rate):
    eye = calculate_statistical_eye(config, stage, phase)
    borders = [sharp_contour(eye, index, target) for index in range(len(eye.errors))]
    # A gap separates the eyes.
    times, voltages = (np.concatenate([np.append(border[axis], np.nan) for border in borders]) for axis in (0, 1))
    return times + 1.0, voltages, find_rare_area(eye, target, shown_rate)
