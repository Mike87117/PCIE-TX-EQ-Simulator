"""Window that shows how wrong PAM4 decisions cause more errors, and what precoding changes."""

from dataclasses import dataclass

import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.burst_view import (
    BURST_AXIS, BURST_HEADERS, BURST_PLOTS, COUNTS, COUNT_TIP, RECEIVERS, at_least, burst_range, burst_rows, describe_bursts,
)
from pcie_eq.error_bursts import burst_key, calculate_error_bursts
from pcie_eq.gui.answer_head import AnswerHead, details_label
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import line_pen
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.window_answers import burst_answer

__all__ = ["ErrorBurstWindow"]

_POINTS = ("t", "o", "s")


@dataclass(frozen=True)
class _Inputs:
    config: Pam4SimulationConfig
    count: int
    key: tuple


class ErrorBurstWindow(KeyedWindow):
    """Follows the settings while it is open. get_config() returns the PAM4 simulation config."""

    def __init__(self, main_window, title, get_config):
        super().__init__(main_window, title)
        self._config = get_config

    def _build(self):
        self.count_combo = QComboBox()
        for name, count in COUNTS.items():
            self.count_combo.addItem(name, count)
        self.count_combo.setCurrentIndex(1)
        set_tip(self.count_combo, COUNT_TIP)
        self.count_combo.currentIndexChanged.connect(self.update_now)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (link_label(QLabel("Symbols"), self.count_combo), self.count_combo, self.status):
            top.addWidget(widget)
        top.addWidget(self._make_progress(), stretch=1)

        self.table = QTableWidget(len(RECEIVERS), len(BURST_HEADERS))
        self.table.setHorizontalHeaderLabels(BURST_HEADERS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)

        self.plots, self.lines = [], []
        for title, axis, _ in BURST_PLOTS:
            plot = Plot(title=title)
            plot.setLabel("left", BURST_AXIS)
            plot.setLabel("bottom", axis)
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            plot.addLegend(offset=(-10, 10))
            for side in ("left", "bottom"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            self.plots.append(plot)
            self.lines.append([
                plot.plot(pen=line_pen(color, is_dashed), symbol=symbol, symbolSize=7,
                          symbolPen=None, symbolBrush=pg.mkBrush(color), name=name)
                for (_, name, color, is_dashed, _), symbol in zip(RECEIVERS, _POINTS)
            ])
        self._charts = charts = QHBoxLayout()
        for plot in self.plots:
            charts.addWidget(plot)

        self.summary = details_label()
        self.head = AnswerHead(self.parent(), "PAM4 Error Bursts", is_pam4=True)
        self.summary.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.head)
        layout.addLayout(top)
        layout.addWidget(self.table)
        layout.addLayout(charts, stretch=1)
        layout.addWidget(self.summary)
        layout.addStretch()  # Keeps the head at the top while there is no plot.
        self._fill_table()
        self.table.resizeRowsToContents()
        self.table.setFixedHeight(
            self.table.horizontalHeader().sizeHint().height() + sum(map(self.table.rowHeight, range(len(RECEIVERS)))) + 4
        )
        resize_within_screen(self, 940, 800, self.parent().screen())

    def _take_inputs(self):
        config, count = self._config(), self.count_combo.currentData()
        return _Inputs(config, count, burst_key(config, count))

    @staticmethod
    def _calculate(inputs, report):
        return calculate_error_bursts(inputs.config, inputs.count, report)

    # ---------- Drawing ----------

    def _fill_table(self):
        for row, ((_, name, _, _, tip), texts) in enumerate(zip(RECEIVERS, burst_rows(self.result))):
            for column, text in enumerate([name, *texts]):
                item = QTableWidgetItem(text)
                set_tip(item, tip)
                if column:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, column, item)

    def _draw(self):
        result = self.result
        for lines in self.lines:
            for line in lines:
                line.setData([], [])
        self._fill_table()
        answer = self._missing_answer() if result is None else burst_answer(result)
        self.head.show_answer(answer)
        for widget in (self.table, *self.plots):
            widget.setVisible(not answer.has_nothing)
        self.layout().setStretchFactor(self._charts, 0 if answer.has_nothing else 1)
        if result is None:
            self.summary.setText("")
            return
        for plot, lines, (_, _, name) in zip(self.plots, self.lines, BURST_PLOTS):
            for line, (attribute, *_) in zip(lines, RECEIVERS):
                line.setData(*at_least(getattr(getattr(result, attribute), name), result.symbols))
            across, up = burst_range(result, name)
            plot.setXRange(*across, padding=0)
            plot.setYRange(*up, padding=0)
        self.summary.setText("\n".join(describe_bursts(result, self.inputs.count)))
