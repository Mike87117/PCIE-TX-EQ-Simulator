"""Window that shows how much of the eye width each type of jitter takes."""

from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.gui.help_language import explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import line_pen, make_target_combo, prepare_plot
from pcie_eq.help_texts import WINDOW_SETUP
from pcie_eq.jitter_breakdown import ALL_TYPES, BREAKDOWN, breakdown_key, calculate_jitter_breakdown
from pcie_eq.jitter_view import (
    JITTER_HEADERS, JITTER_ROWS, NO_JITTER_TEXT, describe_jitter, drawn_eye, jitter_texts,
)
from pcie_eq.metrics import has_jitter
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.result_texts import TARGETS, TIME_LABEL
from pcie_eq.statistical_eye import FLOOR

__all__ = ["JitterWindow"]


@dataclass(frozen=True)
class _Inputs:
    config: NrzSimulationConfig | Pam4SimulationConfig
    stage: str
    key: tuple


class JitterWindow(KeyedWindow):
    """Follows the settings while it is open. inputs() returns (simulation config, stage name)."""

    def __init__(self, main_window, title, is_pam4, inputs):
        super().__init__(main_window, title)
        self._is_pam4, self._config = is_pam4, inputs

    def _build(self):
        self.target_combo = make_target_combo(self._is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (link_label(QLabel("Target Error Rate"), self.target_combo), self.target_combo, self.status):
            top.addWidget(widget)
        top.addWidget(self._make_progress(), stretch=1)
        self.message = explanation_label("")
        self.message.setStyleSheet("font-weight: bold")
        self.message.hide()

        self.table = QTableWidget(len(BREAKDOWN), len(JITTER_HEADERS))
        self.table.setHorizontalHeaderLabels(JITTER_HEADERS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.plot = Plot(title="Smallest Eye: Bathtub Curves" if self._is_pam4 else "Bathtub Curves")
        self.plot.setLabel("left", "Error Rate (power of 10)")
        # One row above the curves.
        self.plot.addLegend(colCount=len(JITTER_ROWS)).anchor(itemPos=(0.5, 0), parentPos=(0.5, 0), offset=(0, 2))
        self.lines = {
            kind: self.plot.plot(pen=line_pen(color, is_dashed), name=name)
            for kind, (name, color, is_dashed, _) in JITTER_ROWS.items()
        }
        self.target_line = pg.InfiniteLine(
            angle=0, pen=pg.mkPen((200, 200, 200), style=Qt.DashLine),
            label="Target", labelOpts={"position": 0.05, "color": (200, 200, 200)},
        )
        self.plot.addItem(self.target_line)
        prepare_plot(self.plot)

        self.summary = QLabel()
        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["Jitter Breakdown"]))
        layout.addLayout(top)
        layout.addWidget(self.message)
        layout.addWidget(self.table)
        layout.addWidget(self.plot, stretch=1)
        layout.addWidget(self.summary)
        self._fill_table({kind: [""] * 3 for kind in BREAKDOWN})
        self.table.resizeRowsToContents()
        self.table.setFixedHeight(
            self.table.horizontalHeader().sizeHint().height() + sum(map(self.table.rowHeight, range(len(BREAKDOWN)))) + 4
        )
        resize_within_screen(self, 760, 660, self.parent().screen())

    def _take_inputs(self):
        config, stage = self._config()
        return _Inputs(config, stage, breakdown_key(config, stage))

    @staticmethod
    def _calculate(inputs, report):
        return calculate_jitter_breakdown(inputs.config, inputs.stage, TARGETS.values(), report)

    # ---------- Drawing ----------

    def _fill_table(self, rows):
        for row, (kind, (name, *_, tip)) in enumerate(JITTER_ROWS.items()):
            for column, text in enumerate([name, *rows[kind]]):
                item = QTableWidgetItem(text)
                set_tip(item, tip)
                if column:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, column, item)

    def _draw(self):
        eyes, name = self.result, self.target_combo.currentText()
        target, units = TARGETS[name], self.parent().units.for_tab(self._is_pam4)
        for item in (*self.lines.values(), self.target_line):
            item.setVisible(eyes is not None)
        is_without = eyes is not None and not has_jitter(self.inputs.config)
        set_explanation(self.message, NO_JITTER_TEXT if is_without else "")
        self.message.setVisible(is_without)
        if eyes is None:
            self._fill_table({kind: [""] * 3 for kind in BREAKDOWN})
            self.summary.clear()
            return

        config = self.inputs.config
        self._fill_table(jitter_texts(config, eyes, target, units))
        everything, index = eyes[ALL_TYPES], drawn_eye(eyes, target)
        for kind, line in self.lines.items():
            line.setData(eyes[kind].offset_ui, np.log10(eyes[kind].bathtub(index)))
        self.target_line.setValue(np.log10(target))
        self.plot.getAxis("bottom").setScale(units.time_scale)
        self.plot.setLabel("bottom", TIME_LABEL + units.time_unit)
        self.plot.setXRange(everything.offset_ui[0], everything.offset_ui[-1], padding=0)
        self.plot.setYRange(np.log10(FLOOR), 1.5, padding=0.02)  # With room for the legend.
        self.summary.setText("\n".join(describe_jitter(config, eyes, self.inputs.stage, target, name, units)))
