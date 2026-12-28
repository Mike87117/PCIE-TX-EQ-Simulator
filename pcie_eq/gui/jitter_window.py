"""Window that shows how much of the eye width each type of jitter takes."""

from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.gui.help_language import explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import TARGETS, TIME_LABEL, make_target_combo, prepare_plot
from pcie_eq.jitter_breakdown import (
    ALL_TYPES, BREAKDOWN, DETERMINISTIC, DUTY_CYCLE, NO_JITTER, RANDOM, breakdown_key, calculate_jitter_breakdown,
    total_jitter,
)
from pcie_eq.metrics import has_jitter
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.preset_compare import smallest_opening
from pcie_eq.statistical_eye import FLOOR

__all__ = ["JitterWindow"]

# Name, color, line and tooltip.
_ROWS = {
    NO_JITTER: ("No jitter", (170, 170, 170), Qt.DashLine, "The eye with all other settings, but without any jitter."),
    RANDOM: ("RJ only", (80, 170, 255), Qt.SolidLine, "Only the random jitter, which is Jitter in the main window."),
    DETERMINISTIC: ("DJ only", (255, 165, 0), Qt.SolidLine, "Only the deterministic jitter."),
    DUTY_CYCLE: ("DCD only", (90, 200, 90), Qt.SolidLine, "Only the duty cycle distortion."),
    ALL_TYPES: ("All together", (255, 110, 110), Qt.SolidLine, "The eye with all of your settings."),
}
_HEADERS = ("Jitter", "Setting", "Eye Width", "Width Lost")
_NO_JITTER_TEXT = "All jitter is 0. Set Jitter, DJ or DCD in the main window."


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

        self.table = QTableWidget(len(BREAKDOWN), len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.plot = Plot(title="Smallest Eye: Bathtub Curves" if self._is_pam4 else "Bathtub Curves")
        self.plot.setLabel("left", "Error Rate (power of 10)")
        # One row above the curves.
        self.plot.addLegend(colCount=len(_ROWS)).anchor(itemPos=(0.5, 0), parentPos=(0.5, 0), offset=(0, 2))
        self.lines = {
            kind: self.plot.plot(pen=pg.mkPen(color, width=2, style=style), name=name)
            for kind, (name, color, style, _) in _ROWS.items()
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
        for row, (kind, (name, *_, tip)) in enumerate(_ROWS.items()):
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
        set_explanation(self.message, _NO_JITTER_TEXT if is_without else "")
        self.message.setVisible(is_without)
        if eyes is None:
            self._fill_table({kind: [""] * 3 for kind in BREAKDOWN})
            self.summary.clear()
            return

        config = self.inputs.config
        openings = {kind: smallest_opening(eye, target) for kind, eye in eyes.items()}
        widest = openings[NO_JITTER]
        settings = {
            NO_JITTER: "", ALL_TYPES: "", RANDOM: f"{units.time(config.jitter_rms)} RMS",
            DETERMINISTIC: f"{units.time(config.jitter_dj)} p-p", DUTY_CYCLE: f"{units.time(config.jitter_dcd)} p-p",
        }
        rows = {}
        for kind, opening in openings.items():
            lost = ""
            if kind != NO_JITTER and widest.height > 0.0 and opening.height > 0.0:
                lost = units.time(max(widest.width_ui - opening.width_ui, 0.0))
            rows[kind] = [settings[kind], units.time(opening.width_ui) if opening.height > 0.0 else "closed", lost]
        self._fill_table(rows)

        # The same eye for all lines: for PAM4, the one that is the smallest with all types.
        everything = eyes[ALL_TYPES]
        found = [everything.opening(index, target) for index in range(len(everything.errors))]
        index = min(range(len(found)), key=lambda eye: (found[eye].width_ui, -found[eye].error_rate))
        for kind, line in self.lines.items():
            line.setData(eyes[kind].offset_ui, np.log10(eyes[kind].bathtub(index)))
        self.target_line.setValue(np.log10(target))
        self.plot.getAxis("bottom").setScale(units.time_scale)
        self.plot.setLabel("bottom", TIME_LABEL + units.time_unit)
        self.plot.setXRange(everything.offset_ui[0], everything.offset_ui[-1], padding=0)
        self.plot.setYRange(np.log10(FLOOR), 1.5, padding=0.02)  # With room for the legend.
        self.summary.setText("\n".join(self._describe(config, openings, name, units)))

    def _describe(self, config, openings, name, units):
        lines = [f"Measured after: {self.inputs.stage}, at an error rate of {name}"]
        if not has_jitter(config):
            return lines
        total, factor = total_jitter(config, TARGETS[name])
        lines.append(f"Total jitter of the transmitter: TJ = DJ + DCD + {factor:.2f} x RJ = {units.time(total)}")
        before, after = openings[NO_JITTER], openings[ALL_TYPES]
        if before.height <= 0.0:
            lines.append("The eye is closed even without jitter.")
        elif after.height <= 0.0:
            lines.append("All types together close the eye.")
        else:
            lost = before.width_ui - after.width_ui
            compared = "more" if lost > total else "less"
            lines.append(f"The eye loses {units.time(lost)}, which is {units.time(abs(lost - total))} {compared} than TJ.")
        return lines
