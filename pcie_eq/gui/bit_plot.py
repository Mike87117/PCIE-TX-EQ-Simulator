"""The signal symbol by symbol: where each one should be sampled, and where it really is."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt, pyqtSignal

from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.overview_plots import MARKED_COLOR, PlotNames
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.tab_layout import CHANNEL_COLOR

__all__ = ["BitPlot"]

_BEFORE, _AFTER, _MOVED, _WRONG = "w", (100, 200, 255), (255, 176, 0), (255, 80, 80)
# The signal before the CTLE looks as in the tile of the channel, but stays in the background.
_WITHOUT_EQ = pg.mkPen((165, 172, 182), width=1, style=Qt.DashLine)
_BEFORE_CTLE, _BEFORE_CTLE_NAME = pg.mkPen((*CHANNEL_COLOR, 120), width=1), pg.mkPen((*CHANNEL_COLOR, 200), width=2)
_TARGET_BRUSH, _MARKED_BRUSH = (120, 170, 255, 62), (*MARKED_COLOR, 60)
_TARGET_NAME = (48, 66, 98)  # As the shaded half looks on the black background.
_BITS, _FEW_BITS = 16, 9
# In a narrow plot, there are fewer bits, and no columns with all samples.
_NARROW = 380
_COLUMN, _COLUMN_WIDTH = 2.6, 1.9


class BitPlot(Plot):
    """
    A short part of the signal after one stage, with a dot at the sample of each bit.

    A dot has to be in the shaded part. For NRZ this is the half above the middle for a 1, and below it for a 0, and for
    PAM4 one of four bands. On the right are the samples of all symbols. For the DFE, each sample is shown before and
    after its correction. marked has the symbol below the mouse, or without one the worst of the visible ones. A bit is
    the symbol of NRZ, and stands here for both.

    texts: Of the tab. levels: The name of each level, from the lowest to the highest.
    """

    marked = pyqtSignal(int)
    resized = pyqtSignal()

    def __init__(self, texts, levels):
        super().__init__(title=" ")
        self._levels = levels
        self.setMouseEnabled(x=False, y=False)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.showGrid(x=False, y=True)
        self.getAxis("left").enableAutoSIPrefix(False)
        self.targets = pg.BarGraphItem(x=[], height=[], width=1.0, brush=_TARGET_BRUSH, pen=None)
        self.marked_band = pg.BarGraphItem(x=[], height=[], width=1.0, brush=_MARKED_BRUSH, pen=None)
        for item in (self.targets, self.marked_band):
            self.addItem(item, ignoreBounds=True)
        self.limits = [pg.InfiniteLine(angle=0, pen=pg.mkPen("y", width=1, style=Qt.DashLine)) for _ in levels[1:]]
        for line in self.limits:
            self.addItem(line)
        # The two bits of a level say more than its voltage. A 1 above a 0 needs no names.
        self._has_level_names = len(levels) > 2
        if self._has_level_names:
            self.showAxis("right")
            axis = self.getAxis("right")
            axis.setGrid(False)
            axis.setStyle(tickLength=0)
            axis.setTextPen("w")
        self.reference = self.plot(pen=_WITHOUT_EQ)
        self.curve = self.plot()
        self.marked_curve = self.plot(pen=pg.mkPen(MARKED_COLOR, width=3))
        self.moves = self.plot(pen=pg.mkPen(_MOVED, width=3), connect="pairs")
        self.before = self._dots(10, pg.mkBrush("k"), pg.mkPen(_BEFORE, width=2))
        self.after = self._dots(9, pg.mkBrush(_AFTER), None)
        self.all_before = self._dots(4, pg.mkBrush(_BEFORE), None)
        self.all_after = self._dots(4, pg.mkBrush(_AFTER), None)
        self.separator = pg.InfiniteLine(angle=90, pen=pg.mkPen((120, 120, 120)))
        self.addItem(self.separator, ignoreBounds=True)
        # The dots of the plot have a color each, which the name cannot show. Without a point it would not have a color.
        after_look = pg.PlotDataItem([0], [0], pen=None, symbol="o", symbolSize=9, symbolBrush=_AFTER, symbolPen=None)
        self.names = PlotNames(self, texts.plot_names, (
            ("old", self.before), ("moved", pg.mkPen(_MOVED, width=3)), ("new", after_look),
            ("target", pg.mkPen(_TARGET_NAME, width=12)), *([("limit", self.limits[0].pen)] if self._has_level_names else []),
            ("without_eq", _WITHOUT_EQ), ("before_ctle", _BEFORE_CTLE_NAME), ("wrong", pg.mkPen(_WRONG, width=8)),
        ))
        set_tip(self, texts.bits_tip)
        self.bits = np.array([], dtype=int)
        self.marked_bit = None
        self._hovered = None
        self._wave = self._phase = self._spb = self._has_before = None
        self._symbols = f"{texts.symbol}s"
        self.scene().sigMouseMoved.connect(self._on_mouse_moved)

    def _dots(self, size, brush, pen):
        return self.plot(pen=None, symbol="o", symbolSize=size, symbolBrush=brush, symbolPen=pen)

    @property
    def is_narrow(self):
        return self.width() < _NARROW

    def draw(
        self, wave, color, phase, spb, sent, thresholds, first, warmup, end, before=None, reference=None, reference_name=None,
    ):
        """
        Show a signal, whose samples are at phase in each bit.

        sent: The number of the level of each symbol. thresholds: The limits between the levels, from the lowest one.
        first: The first bit to show. end: The end of the voltage axis.
        before: The signal before the DFE. It is then the curve, and wave has the corrected samples.
        reference: Another signal to compare with, whose name is reference_name.
        """
        self._phase, self._spb = phase, spb
        self._wave, self._has_before = wave if before is None else before, before is not None
        count = min(len(sent), (len(wave) - 1 - phase) // spb + 1)
        bits = self.bits = np.arange(first, min(first + (_FEW_BITS if self.is_narrow else _BITS), count))
        self.curve.setPen(pg.mkPen(color, width=2 if before is None else 1))
        self.curve.setData(*self._part(self._wave, bits[0], bits[-1], 0.5))
        self.reference.setPen(_BEFORE_CTLE if reference_name == "before_ctle" else _WITHOUT_EQ)
        self.reference.setData(*(([], []) if reference is None else self._part(reference, bits[0], bits[-1], 0.5)))
        positions = bits - first
        for line, threshold in zip(self.limits, thresholds):
            line.setValue(threshold)
        if self._has_level_names:
            distance = (thresholds[-1] - thresholds[0]) / (len(thresholds) - 1)
            middles = thresholds[0] + distance * (np.arange(len(self._levels)) - 0.5)
            self.getAxis("right").setTicks([list(zip(middles.tolist(), self._levels))])
        low, high = np.array([-np.inf, *thresholds])[sent[:count]], np.array([*thresholds, np.inf])[sent[:count]]
        bottom, top = np.maximum(low[bits], -end), np.minimum(high[bits], end)
        self.targets.setOpts(x=positions, y0=bottom, height=top - bottom)

        def margins(values):
            """How far each sample is inside of its part. Below 0 the receiver reads another level."""
            return np.minimum(values - low, high - values)

        samples = wave[phase::spb][:count]
        shown, is_wrong = samples[bits], margins(samples) <= 0.0
        brushes = np.array([pg.mkBrush(_AFTER), pg.mkBrush(_WRONG)], dtype=object)
        self.after.setData(positions, shown, symbolBrush=list(brushes[is_wrong[bits].astype(int)]))
        has_before = before is not None
        old = before[phase::spb][:count] if has_before else samples
        self.before.setData(*((positions, old[bits]) if has_before else ([], [])))
        self.moves.setData(*(
            (np.repeat(positions, 2), np.column_stack([old[bits], shown]).ravel()) if has_before else ([], [])
        ))
        ticks = [(int(position), self._levels[sent[bit]]) for position, bit in zip(positions, bits)]
        right = positions[-1] + 0.5
        self.separator.setVisible(not self.is_narrow)
        self.separator.setValue(right)
        columns = ()
        if not self.is_narrow:
            every = np.arange(warmup, count)
            # Spread evenly, and in the same way every time, so that the points only move up and down.
            spread = _COLUMN_WIDTH * ((every * 0.618034) % 1.0 - 0.5)
            columns = ((self.all_before, old, "Before"), (self.all_after, samples, "After"))[0 if has_before else 1:]
            for number, (dots, values, name) in enumerate(columns):
                center = right + _COLUMN * (number + 0.5)
                wrong = margins(values)[every] <= 0.0
                dots.setData(center + spread, values[every], symbolBrush=(
                    list(brushes[wrong.astype(int)]) if dots is self.all_after else pg.mkBrush(_BEFORE)
                ))
                ticks.append((center, name if has_before else f"All {self._symbols.lower()}"))
        if len(columns) < 2:
            self.all_before.setData([], [])
        if not columns:
            self.all_after.setData([], [])
        self.getAxis("bottom").setTicks([ticks])
        self.setLabel("bottom", f"Sent {self._symbols}")
        self.setXRange(-0.5, right + _COLUMN * len(columns), padding=0)
        self.setYRange(-end, end, padding=0)
        has_wrong = is_wrong[bits].any() or (not self.is_narrow and is_wrong[warmup:].any())
        dfe_names = ("old", "moved", "new") if has_before else ()
        names = [*dfe_names, "target", "limit" if self._has_level_names else None, reference_name, "wrong" if has_wrong else None]
        self.names.show_names([name for name in names if name], ["wrong"])
        self._worst = int(bits[np.argmin(margins(samples)[bits])])
        self._mark()

    def _part(self, wave, first, last, margin):
        """Return the times, in bits from the first visible one, and the voltages around the samples of some bits."""
        steps = np.arange(
            max(0, round((first - margin) * self._spb) + self._phase),
            min(len(wave), round((last + margin) * self._spb) + self._phase + 1),
        )
        return (steps - self._phase) / self._spb - self.bits[0], wave[steps]

    # ---------- One bit ----------

    def _on_mouse_moved(self, position):
        box = self.getViewBox()
        inside = box.sceneBoundingRect().contains(position)
        self._hover(round(box.mapSceneToView(position).x()) if inside else None)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hover(None)

    def _hover(self, position):
        if position is not None and not 0 <= position < self.bits.size:
            position = None
        if position != self._hovered:
            self._hovered = position
            if self.bits.size:
                self._mark()

    def _mark(self):
        has_hovered = self._hovered is not None and self._hovered < self.bits.size
        self.marked_bit = int(self.bits[self._hovered]) if has_hovered else self._worst
        # The curve is the one before the DFE, but the line in the eye is the one after it.
        self.marked_curve.setData(*(
            ([], []) if self._has_before else self._part(self._wave, self.marked_bit, self.marked_bit, 0.5)
        ))
        end = self.getViewBox().viewRange()[1][1]
        self.marked_band.setOpts(x=[self.marked_bit - self.bits[0]], y0=[-end], height=[2 * end])
        self.marked.emit(self.marked_bit)

    def resizeEvent(self, event):
        was_narrow = getattr(self, "_was_narrow", None)
        super().resizeEvent(event)
        self._was_narrow = self.is_narrow
        if was_narrow is not None and was_narrow != self._was_narrow:
            self.resized.emit()

    def show_title(self, title):
        self.setTitle(translate(title))
        self.names.show_names()
