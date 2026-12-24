"""Window that compares the current settings of one tab with a reference that was kept earlier."""

from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.gui.preset_table import format_numbers, opening_texts
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.settings_summary import settings_rows
from pcie_eq.gui.statistical_window import (
    NRZ_EYES, OPENING_TIP, PAM4_EYES, TARGETS, FollowingWindow, StatisticalEyePlot, format_rate, make_target_combo,
)
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import measure_nrz_stage, smallest_opening
from pcie_eq.statistical_eye import FLOOR, StatisticalEye, calculate_statistical_eye

__all__ = ["CompareWindow", "Measured", "changed_settings", "result_rows"]

REFERENCE_COLOR = (255, 90, 200)
BETTER_COLOR, WORSE_COLOR = QColor(214, 240, 214), QColor(250, 220, 215)
NOTE = (
    "The statistical values are calculated for endless random data. The simulated eye and the errors come from one "
    "short sequence. This is a simplified model: small differences are not meaningful."
)


@dataclass(frozen=True)
class _Settings:
    config: object
    is_pam4: bool
    stage: str
    texts: tuple    # (name, value) pairs
    state: dict     # For returning to these settings.


@dataclass(frozen=True)
class Measured:
    eye: StatisticalEye
    simulated_eye: float
    errors: int
    symbols: int


def _measure(settings):
    config, stage = settings.config, settings.stage
    simulation = run_simulation(config)
    if settings.is_pam4:
        found = simulation.stages[stage]
        simulated = found.eye_metrics["minimum_eye"], found.symbol_errors, simulation.measured_symbols
    else:
        simulated = measure_nrz_stage(simulation, config, stage)
    return Measured(calculate_statistical_eye(config, stage), *simulated)


# ---------- Table contents ----------

def _change(before, after, digits, is_larger_better=True):
    """Return (text, verdict) for two numbers as they are shown. The verdict is 1 for better and -1 for worse."""
    change = round(round(after, digits) - round(before, digits), digits)
    if change == 0.0:
        return "", 0
    return f"{change:+.{digits}f}", 1 if (change > 0) == is_larger_better else -1


def _opening_change(before, after, value, digits):
    if before.height > 0.0 and after.height > 0.0:
        return _change(getattr(before, value), getattr(after, value), digits)
    if before.height > 0.0:
        return "now closed", -1
    return ("now open", 1) if after.height > 0.0 else ("", 0)


def _rate_change(before, after):
    if format_rate(before) == format_rate(after):
        return "", 0
    low, high = sorted((max(before, FLOOR), max(after, FLOOR)))
    factor = high / low
    shown = f"{factor:.1f}" if factor < 9.95 else f"{factor:.0f}" if factor < 9999.5 else f"{factor:.0e}"
    # Below the floor only a limit is known.
    limit = "over " if low <= FLOOR else ""
    return (f"{limit}{shown} times lower", 1) if after < before else (f"{limit}{shown} times higher", -1)


def result_rows(reference, current, target, is_pam4):
    """Return (name, reference, current, difference, verdict) for every result."""
    before, after = smallest_opening(reference.eye, target), smallest_opening(current.eye, target)
    smallest, errors = ("Smallest Eye ", "Symbol") if is_pam4 else ("Eye ", "Bit")
    heights, widths = zip(opening_texts(before), opening_texts(after))
    return [
        (f"Statistical {smallest}Height", *heights, *_opening_change(before, after, "height", 4)),
        (f"Statistical {smallest}Width (UI)", *widths, *_opening_change(before, after, "width_ui", 3)),
        ("Error Rate at the Sampling Point", format_rate(before.error_rate), format_rate(after.error_rate),
         *_rate_change(before.error_rate, after.error_rate)),
        (f"Simulated {smallest}Height", format_numbers([reference.simulated_eye], 4),
         format_numbers([current.simulated_eye], 4), *_change(reference.simulated_eye, current.simulated_eye, 4)),
        (f"Simulated {errors} Errors", f"{reference.errors} of {reference.symbols}",
         f"{current.errors} of {current.symbols}", *_change(reference.errors, current.errors, 0, is_larger_better=False)),
    ]


def changed_settings(reference, current):
    """Return (name, reference, current) for every setting that is shown differently."""
    rows = [
        (name, before, after)
        for (name, before), (_, after) in zip(reference.texts, current.texts) if before != after
    ]
    # Different things can have the same description.
    names, texts = {name for name, _, _ in rows}, dict(reference.texts)
    if "Test Pattern" not in names and not np.array_equal(reference.config.symbols, current.config.symbols):
        rows.append(("Test Pattern", texts["Test Pattern"], "Another random sequence"))
    if "Channel" not in names and reference.config.channel != current.config.channel:
        rows.append(("Channel", texts["Channel"], "Another channel with the same description"))
    return rows


class CompareWindow(FollowingWindow):
    """
    The settings at the first opening become the reference. It stays until another one is kept.

    inputs() returns (simulation config, stage name). restore(state) goes back to a captured state.
    """

    def __init__(self, main_window, title, is_pam4, inputs, restore):
        super().__init__(main_window, title)
        self._is_pam4, self._config, self._restore = is_pam4, inputs, restore
        self.reference = None   # (settings, measured)

    _calculate = staticmethod(_measure)

    def _take_inputs(self):
        window, (config, stage) = self.parent(), self._config()
        texts = ("Measured After", stage), *settings_rows(window, self._is_pam4, config)
        return _Settings(config, self._is_pam4, stage, texts, window.undo_history.current_state())

    def _on_calculated(self, inputs, result):
        if self.reference is None:
            self.reference = inputs, result

    def _build(self):
        self.target_combo = make_target_combo(self._is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        self.keep_button = QPushButton("Keep Current as Reference")
        self.keep_button.setToolTip("Compare with the current settings from now on.")
        self.keep_button.clicked.connect(self.keep_current)
        self.return_button = QPushButton("Return to Reference")
        self.return_button.setToolTip("Use the settings of the reference again. Undo (Ctrl+Z) brings the current ones back.")
        self.return_button.clicked.connect(self.return_to_reference)
        top = QHBoxLayout()
        top.addWidget(QLabel("Target Error Rate"))
        top.addWidget(self.target_combo)
        top.addWidget(self.status, stretch=1)
        for button in (self.keep_button, self.return_button):
            button.setAutoDefault(False)  # Enter in this window must not press a button.
            top.addWidget(button)

        eyes = PAM4_EYES if self._is_pam4 else NRZ_EYES
        self.reference_plot = StatisticalEyePlot(eyes, "Reference")
        self.current_plot = StatisticalEyePlot(eyes, "Current (pink: contour of the reference)")
        pen = pg.mkPen(REFERENCE_COLOR, width=2, style=Qt.DotLine)
        self.reference_contours = [self.current_plot.plot(pen=pen) for _ in eyes]
        self.current_plot.setXLink(self.reference_plot)
        self.current_plot.setYLink(self.reference_plot)
        plots = QHBoxLayout()
        plots.addWidget(self.reference_plot)
        plots.addWidget(self.current_plot)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", "Reference", "Current", "Difference"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        note = QLabel(NOTE)
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(plots, stretch=3)
        layout.addWidget(self.table, stretch=2)
        layout.addWidget(note)
        resize_within_screen(self, 1080, 800, self.parent().screen())

    def _set_status(self, text):
        super()._set_status(text)
        # While something is calculated, the shown results do not belong to the current settings.
        is_ready = not self.is_busy() and self.result is not None
        is_changed = is_ready and bool(changed_settings(self.reference[0], self.inputs))
        self.keep_button.setEnabled(is_changed)
        self.return_button.setEnabled(is_changed)

    def keep_current(self):
        self.reference = self.inputs, self.result
        self._draw()
        self._set_status("")

    def return_to_reference(self):
        self._restore(self.reference[0].state)

    def _draw(self):
        if self.reference is None or self.result is None:
            for plot in (self.reference_plot, self.current_plot):
                plot.draw(None, None)
            for line in self.reference_contours:
                line.setData([], [])
            self.table.setRowCount(0)
            return
        (settings, measured), target = self.reference, TARGETS[self.target_combo.currentText()]
        limits = self.reference_plot.draw(measured.eye, target), self.current_plot.draw(self.result.eye, target)
        self.reference_plot.show_voltage(max(limits))
        for index, line in enumerate(self.reference_contours):
            line.setData(*measured.eye.contour(index, target))
        self._fill_table(
            result_rows(measured, self.result, target, self._is_pam4), changed_settings(settings, self.inputs)
        )

    def _fill_table(self, results, settings):
        self.table.clearSpans()
        self.table.setRowCount(len(results) + 1 + len(settings))
        for row, (*texts, verdict) in enumerate(results):
            for column, text in enumerate(texts):
                self._set_cell(row, column, text)
            if row < 2:
                self.table.item(row, 0).setToolTip(OPENING_TIP)
            if verdict:
                self.table.item(row, 3).setBackground(BETTER_COLOR if verdict > 0 else WORSE_COLOR)
                self.table.item(row, 3).setForeground(QColor(0, 0, 0))
        title = len(results)
        self._set_cell(title, 0, "Changed Settings")
        self._set_cell(title, 1, "" if settings else "None. Change something in the main window to compare it.")
        self.table.setSpan(title, 1, 1, 3)
        font = QFont(self.table.font())
        font.setBold(True)
        self.table.item(title, 0).setFont(font)
        for row, texts in enumerate(settings, title + 1):
            for column, text in enumerate((*texts, "")):
                self._set_cell(row, column, text)
        self.table.resizeRowsToContents()

    def _set_cell(self, row, column, text):
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        self.table.setItem(row, column, item)
