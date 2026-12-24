"""Window that shows how wrong PAM4 decisions cause more errors, and what precoding changes."""

from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.error_bursts import burst_key, calculate_error_bursts
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import format_rate
from pcie_eq.models import Pam4SimulationConfig

__all__ = ["ErrorBurstWindow"]

_COUNTS = {"1 million": 10 ** 6, "10 million": 10 ** 7, "100 million": 10 ** 8}
# Attribute of the result, name, color, line and point.
_RECEIVERS = (
    ("ideal", "Correct feedback", (170, 170, 170), Qt.DashLine, "t"),
    ("plain", "Real feedback", (255, 165, 0), Qt.SolidLine, "o"),
    ("precoded", "Real feedback, precoding", (80, 170, 255), Qt.SolidLine, "s"),
)
_ROW_TIPS = (
    "As if the DFE always knew the sent symbols. The statistical eye assumes this too.",
    "The DFE feeds back its own decisions. A wrong one disturbs the next symbols.",
    "The transmitter sends each symbol minus the one it sent before, and the receiver adds them again.\n"
    "Errors that alternate between too high and too low cancel, but the end of a burst becomes a new error.",
)
_HEADERS = ("Receiver", "Symbol Error Rate", "Bit Error Rate", "Bursts", "Errors per Burst", "Longest (Symbols)")
_FEW = 100
_NOTE = (
    "Always measured after the DFE with its current taps, for random symbols, at the sampling phase of the DFE view. "
    "A burst ends after as many correct symbols as the DFE has taps, so it can contain correct symbols. "
    "There is no error correction. This is a teaching model and not a compliance result."
)


@dataclass(frozen=True)
class _Inputs:
    config: Pam4SimulationConfig
    count: int
    key: tuple


def _at_least(values, symbols):
    """Return (x, log10 of the bursts with at least x, for each symbol)."""
    if values.size == 0:
        return np.array([]), np.array([])
    counts = np.cumsum(np.bincount(values)[::-1])[::-1][1:]
    return np.arange(1, counts.size + 1), np.log10(counts / symbols)


class ErrorBurstWindow(KeyedWindow):
    """Follows the settings while it is open. get_config() returns the PAM4 simulation config."""

    def __init__(self, main_window, title, get_config):
        super().__init__(main_window, title)
        self._config = get_config

    def _build(self):
        self.count_combo = QComboBox()
        for name, count in _COUNTS.items():
            self.count_combo.addItem(name, count)
        self.count_combo.setCurrentIndex(1)
        self.count_combo.setToolTip(
            "More symbols show rarer errors, but take longer.\nThe simulation ends sooner when it has seen many errors."
        )
        self.count_combo.currentIndexChanged.connect(self.update_now)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (QLabel("Symbols"), self.count_combo, self.status):
            top.addWidget(widget)
        top.addWidget(self._make_progress(), stretch=1)

        self.table = QTableWidget(len(_RECEIVERS), len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)

        self.plots, self.lines = [], []
        for title, axis in (
            ("Wrong Symbols per Burst", "Wrong Symbols"),
            ("Burst Length", "Symbols from the First to the Last Error"),
        ):
            plot = pg.PlotWidget(title=title)
            plot.setLabel("left", "At Least This Many, per Symbol (power of 10)")
            plot.setLabel("bottom", axis)
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            plot.addLegend(offset=(-10, 10))
            for side in ("left", "bottom"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            self.plots.append(plot)
            self.lines.append([
                plot.plot(pen=pg.mkPen(color, width=2, style=style), symbol=symbol, symbolSize=7,
                          symbolPen=None, symbolBrush=pg.mkBrush(color), name=name)
                for _, name, color, style, symbol in _RECEIVERS
            ])
        charts = QHBoxLayout()
        for plot in self.plots:
            charts.addWidget(plot)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        note = QLabel(_NOTE)
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table)
        layout.addLayout(charts, stretch=1)
        layout.addWidget(self.summary)
        layout.addWidget(note)
        self._fill_table([[""] * (len(_HEADERS) - 1)] * len(_RECEIVERS))
        self.table.resizeRowsToContents()
        self.table.setFixedHeight(
            self.table.horizontalHeader().sizeHint().height() + sum(map(self.table.rowHeight, range(len(_RECEIVERS)))) + 4
        )
        resize_within_screen(self, 940, 680, self.parent().screen())

    def _take_inputs(self):
        config, count = self._config(), self.count_combo.currentData()
        return _Inputs(config, count, burst_key(config, count))

    @staticmethod
    def _calculate(inputs, report):
        return calculate_error_bursts(inputs.config, inputs.count, report)

    # ---------- Drawing ----------

    def _fill_table(self, rows):
        for row, ((_, name, *_), tip, texts) in enumerate(zip(_RECEIVERS, _ROW_TIPS, rows)):
            for column, text in enumerate([name, *texts]):
                item = QTableWidgetItem(text)
                item.setToolTip(tip)
                if column:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, column, item)

    def _draw(self):
        result = self.result
        for lines in self.lines:
            for line in lines:
                line.setData([], [])
        if result is None:
            self._fill_table([[""] * (len(_HEADERS) - 1)] * len(_RECEIVERS))
            self.summary.setText("")
            return
        found = [getattr(result, attribute) for attribute, *_ in _RECEIVERS]
        self._fill_table([self._row(bursts, result.symbols) for bursts in found])
        for plot, lines, name in zip(self.plots, self.lines, ("sizes", "lengths")):
            for line, bursts in zip(lines, found):
                line.setData(*_at_least(getattr(bursts, name), result.symbols))
            longest = max((int(getattr(bursts, name).max()) for bursts in found if bursts.symbol_errors), default=1)
            plot.setXRange(0.5, max(longest, 5) + 0.5, padding=0)
            plot.setYRange(np.log10(0.5 / result.symbols), 0.0, padding=0)
        self.summary.setText(self._describe(result))

    @staticmethod
    def _row(bursts, symbols):
        if bursts.symbol_errors == 0:
            return ["none", "none", "0", "", ""]
        return [
            f"{bursts.symbol_errors / symbols:.2e}", f"{bursts.bit_errors / (2 * symbols):.2e}",
            f"{bursts.sizes.size:,}", f"{bursts.sizes.mean():.2f}", f"{bursts.lengths.max()}",
        ]

    def _describe(self, result):
        lines = [f"{result.symbols:,} symbols simulated."]
        if result.symbols < self.inputs.count:
            lines[0] += " This is enough here, because there were many errors."
        bursts = result.plain.sizes.size
        if bursts < _FEW:
            seen = "No wrong decision was seen" if bursts == 0 else f"With only {bursts} bursts, these values are rough"
            lines.append(
                f"{seen}. Calculated symbol error rate with correct feedback, from the statistical eye: "
                f"{format_rate(result.calculated_rate)}."
            )
        if bursts:
            plain, precoded = (
                errors.symbol_errors / result.ideal.symbol_errors for errors in (result.plain, result.precoded)
            )
            lines.append(
                f"Symbol errors compared with correct feedback: {plain:.2f} times with real feedback, "
                f"{precoded:.2f} times with precoding."
            )
        return "\n".join(lines)
