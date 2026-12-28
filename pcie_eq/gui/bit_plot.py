"""The signal bit by bit: where each bit should be sampled, and where it really is."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt, pyqtSignal

from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.overview_plots import MARKED_COLOR, PlotNames
from pcie_eq.gui.plot import Plot
from pcie_eq.overview_texts import BITS_TIP

__all__ = ["BitPlot"]

_BEFORE, _AFTER, _MOVED, _WRONG = "w", (100, 200, 255), (255, 176, 0), (255, 80, 80)
_REFERENCE = (165, 172, 182)
_TARGET_BRUSH, _MARKED_BRUSH = (120, 170, 255, 62), (*MARKED_COLOR, 60)
_TARGET_NAME = (48, 66, 98)  # As the shaded half looks on the black background.
_BITS, _FEW_BITS = 16, 9
# In a narrow plot, there are fewer bits, and no columns with all samples.
_NARROW = 380
_COLUMN, _COLUMN_WIDTH = 2.6, 1.9


class BitPlot(Plot):
    """
    A short part of the signal after one stage, with a dot at the sample of each bit.

    A dot has to be in the shaded half: above the middle for a 1, and below it for a 0. On the right are the samples of
    all bits. For the DFE, each sample is shown before and after its correction. marked has the bit below the mouse, or
    without one the worst of the visible bits.
    """

    marked = pyqtSignal(int)
    resized = pyqtSignal()

    def __init__(self):
        super().__init__(title=" ")
        self.setMouseEnabled(x=False, y=False)
        self.setMenuEnabled(False)
        self.hideButtons()
        self.showGrid(x=False, y=True)
        self.getAxis("left").enableAutoSIPrefix(False)
        self.targets = pg.BarGraphItem(x=[], height=[], width=1.0, brush=_TARGET_BRUSH, pen=None)
        self.marked_band = pg.BarGraphItem(x=[], height=[], width=1.0, brush=_MARKED_BRUSH, pen=None)
        for item in (self.targets, self.marked_band):
            self.addItem(item, ignoreBounds=True)
        self.addItem(pg.InfiniteLine(angle=0, pen=pg.mkPen("y", width=1, style=Qt.DashLine)))
        self.reference = self.plot(pen=pg.mkPen(_REFERENCE, width=1, style=Qt.DashLine))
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
        self.names = PlotNames(self, (0, 0), (
            ("target", pg.mkPen(_TARGET_NAME, width=12)), ("without_eq", self.reference.opts["pen"]),
            ("before_ctle", self.reference.opts["pen"]), ("old", self.before),
            ("moved", pg.mkPen(_MOVED, width=3)), ("new", after_look),
            ("wrong", pg.mkPen(_WRONG, width=8)),
        ), columns=3)
        set_tip(self, BITS_TIP)
        self.bits = np.array([], dtype=int)
        self.marked_bit = None
        self._hovered = None
        self._wave = self._phase = self._spb = self._has_before = None
        self.scene().sigMouseMoved.connect(self._on_mouse_moved)

    def _dots(self, size, brush, pen):
        return self.plot(pen=None, symbol="o", symbolSize=size, symbolBrush=brush, symbolPen=pen)

    @property
    def is_narrow(self):
        return self.width() < _NARROW

    def draw(self, wave, color, phase, spb, sent, first, warmup, end, before=None, reference=None, reference_name=None):
        """
        Show a signal, whose samples are at phase in each bit.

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
        self.reference.setData(*(([], []) if reference is None else self._part(reference, bits[0], bits[-1], 0.5)))
        positions = bits - first
        self.targets.setOpts(x=positions, height=np.where(sent[bits] > 0, end, -end))

        samples = wave[phase::spb][:count]
        shown, is_wrong = samples[bits], samples[:count] * sent[:count] <= 0.0
        brushes = np.array([pg.mkBrush(_AFTER), pg.mkBrush(_WRONG)], dtype=object)
        self.after.setData(positions, shown, symbolBrush=list(brushes[is_wrong[bits].astype(int)]))
        has_before = before is not None
        old = before[phase::spb][:count] if has_before else samples
        self.before.setData(*((positions, old[bits]) if has_before else ([], [])))
        self.moves.setData(*(
            (np.repeat(positions, 2), np.column_stack([old[bits], shown]).ravel()) if has_before else ([], [])
        ))
        ticks = [(int(position), "1" if sent[bit] > 0 else "0") for position, bit in zip(positions, bits)]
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
                wrong = values[every] * sent[every] <= 0.0
                dots.setData(center + spread, values[every], symbolBrush=(
                    list(brushes[wrong.astype(int)]) if dots is self.all_after else pg.mkBrush(_BEFORE)
                ))
                ticks.append((center, name if has_before else "All bits"))
        if len(columns) < 2:
            self.all_before.setData([], [])
        if not columns:
            self.all_after.setData([], [])
        self.getAxis("bottom").setTicks([ticks])
        self.setLabel("bottom", "Sent Bits")
        self.setXRange(-0.5, right + _COLUMN * len(columns), padding=0)
        self.setYRange(-end, end, padding=0)
        has_wrong = is_wrong[bits].any() or (not self.is_narrow and is_wrong[warmup:].any())
        dfe_names = ("old", "moved", "new") if has_before else ()
        names = [*dfe_names, "target", reference_name, "wrong" if has_wrong else None]
        self.names.setColumnCount(2 if self.is_narrow else 3)
        self.names.show_names([name for name in names if name])
        self._worst = int(bits[np.argmin(shown * sent[bits])])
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
