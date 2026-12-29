"""Window that compares the current settings of one tab with a reference that was kept earlier."""

from dataclasses import dataclass, replace

import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.compare_view import changed_settings, measure_settings, result_rows
from pcie_eq.gui.answer_head import AnswerHead
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.settings_summary import settings_rows
from pcie_eq.gui.statistical_window import FollowingWindow, StatisticalEyePlot, make_target_combo
from pcie_eq.gui.units import EyeUnits
from pcie_eq.result_texts import NRZ_EYES, OPENING_TIP, PAM4_EYES, TARGETS
from pcie_eq.window_answers import READING_CROSS, READING_REFERENCE, compare_answer

__all__ = ["CompareWindow"]

REFERENCE_COLOR = (255, 90, 200)
BETTER_COLOR, WORSE_COLOR = QColor(214, 240, 214), QColor(250, 220, 215)


@dataclass(frozen=True)
class _Settings:
    config: object
    stage: str
    texts: tuple    # (name, value) pairs
    state: dict     # For returning to these settings.
    units: EyeUnits


class CompareWindow(FollowingWindow):
    """
    The settings at the first opening become the reference. It stays until another one is kept.

    inputs() returns (simulation config, stage name). restore(state) goes back to a captured state.
    """

    def __init__(self, main_window, title, is_pam4, inputs, restore):
        super().__init__(main_window, title)
        self._is_pam4, self._config, self._restore = is_pam4, inputs, restore
        self.reference = None   # (settings, measured)

    @staticmethod
    def _calculate(inputs):
        return measure_settings(inputs.config, inputs.stage)

    def _take_inputs(self):
        window, (config, stage) = self.parent(), self._config()
        texts = ("Measured After", stage), *settings_rows(window, self._is_pam4, config)
        units = window.units.for_tab(self._is_pam4)
        return _Settings(config, stage, texts, window.undo_history.current_state(), units)

    def _on_calculated(self, inputs, result):
        if self.reference is None:
            self.reference = inputs, result

    def _build(self):
        self.target_combo = make_target_combo(self._is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        self.keep_button = QPushButton("Keep Current as Reference")
        set_tip(self.keep_button, "Compare with the current settings from now on.")
        self.keep_button.clicked.connect(self.keep_current)
        self.return_button = QPushButton("Return to Reference")
        set_tip(self.return_button, "Use the settings of the reference again. Undo (Ctrl+Z) brings the current ones back.")
        self.return_button.clicked.connect(self.return_to_reference)
        top = QHBoxLayout()
        top.addWidget(link_label(QLabel("Target Error Rate"), self.target_combo))
        top.addWidget(self.target_combo)
        top.addWidget(self.status, stretch=1)
        for button in (self.keep_button, self.return_button):
            button.setAutoDefault(False)  # Enter in this window must not press a button.
            top.addWidget(button)

        eyes = PAM4_EYES if self._is_pam4 else NRZ_EYES
        self.reference_plot = StatisticalEyePlot(eyes, "Reference")
        self.current_plot = StatisticalEyePlot(eyes, "Current")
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
        layout = QVBoxLayout(self)
        self.head = AnswerHead(self.parent(), "Compare with Reference")
        layout.addWidget(self.head)
        layout.addLayout(top)
        layout.addLayout(plots, stretch=3)
        layout.addWidget(self.table, stretch=2)
        resize_within_screen(self, 1080, 880, self.parent().screen())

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
        # The limits and the swing can have changed since the last calculation.
        new = self.parent().units.for_tab(self._is_pam4)
        if self.reference is None or self.result is None:
            for plot in (self.reference_plot, self.current_plot):
                plot.draw(None, None, new)
            for line in self.reference_contours:
                line.setData([], [])
            self.table.setRowCount(0)
            self.head.add_reading()
            self.head.show_answer(self._missing_answer())
            return
        (settings, measured), target = self.reference, TARGETS[self.target_combo.currentText()]
        self.head.show_answer(compare_answer(self.reference, (self.inputs, self.result), target, new))
        # The reference keeps its own data rate and swing, but both eyes have to reach the present limits.
        old = replace(self.parent().units.at(settings.units.rate), swing_mv=settings.units.swing_mv)
        limits = self.reference_plot.draw(measured.eye, target, old), self.current_plot.draw(self.result.eye, target, new)
        self.reference_plot.show_voltage(max(limits))
        # The eye can be open next to the sampling point, although its height is 0.
        contours = [measured.eye.contour(index, target) for index in range(len(self.reference_contours))]
        has_contour, has_cross = any(times.size for times, _ in contours), old.is_checked(target) or new.is_checked(target)
        self.head.add_reading(*[READING_REFERENCE] * has_contour, *[READING_CROSS] * has_cross)
        self.current_plot.setTitle("Current (pink: contour of the reference)" if has_contour else "Current")
        for line, (times, voltages) in zip(self.reference_contours, contours):
            line.setData(times * old.time_scale / new.time_scale, voltages * old.voltage_scale / new.voltage_scale)
        self._fill_table(
            result_rows(measured, self.result, target, self._is_pam4, old, new), changed_settings(settings, self.inputs)
        )

    def _fill_table(self, results, settings):
        self.table.clearSpans()
        self.table.setRowCount(len(results) + 1 + len(settings))
        for row, (*texts, verdict) in enumerate(results):
            for column, text in enumerate(texts):
                self._set_cell(row, column, text)
            if row < 2:
                set_tip(self.table.item(row, 0), OPENING_TIP)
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
