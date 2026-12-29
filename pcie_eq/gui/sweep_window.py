"""Window with the statistical eye height and width for many values of one setting."""

from dataclasses import dataclass, replace
from functools import partial

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.answer_head import AnswerHead, details_label
from pcie_eq.gui.help_language import explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import make_target_combo
from pcie_eq.result_texts import OPENING_TIP, TARGETS
from pcie_eq.sweep import CTLE, LINE_LOSS, SWEEPS, Sweep, calculate_sweep, make_sweep, sweep_key
from pcie_eq.sweep_view import AUTO_CTLE_TIP, AUTO_TIPS, MISSING, SETTING_TIP, SWEEP_NAMES, SweepView, sweep_stage
from pcie_eq.window_answers import Answer, PLAIN, READING_CLOSED, READING_TOO_SMALL, Phrase, is_large_enough, sweep_answer

__all__ = ["SweepWindow"]

_COLOR, _LIMIT_COLOR, _TOO_SMALL_COLOR = (80, 170, 255), (255, 120, 120), (255, 70, 70, 45)


@dataclass(frozen=True)
class _Inputs:
    """sweep and key are None if the current settings do not use the setting."""
    setting: str
    sweep: Sweep | None
    stage: str
    is_automatic: bool
    is_auto_ctle: bool
    key: tuple | None
    line_rate: str


class SweepWindow(KeyedWindow):
    """
    Follows the settings while it is open. Only the swept setting itself needs no new calculation.

    inputs() returns (simulation config, stage name), and channel_menu() the ChannelMenu of the tab. search_config()
    returns the config whose type of CTLE is tried where the sweep sets the CTLE. This CTLE can be off at present.
    """

    def __init__(self, main_window, title, is_pam4, inputs, channel_menu, search_config):
        super().__init__(main_window, title)
        self._is_pam4, self._config, self._channel_menu = is_pam4, inputs, channel_menu
        self._search_config = search_config

    def _build(self):
        self.setting_combo = QComboBox()
        for setting in SWEEPS:
            self.setting_combo.addItem(SWEEP_NAMES[setting], setting)
        set_tip(self.setting_combo, SETTING_TIP)
        if self.parent().sweeps_loss_first and self._channel_menu().line_channel is not None:
            # The easiest question to understand: how much loss the link can have.
            self.setting_combo.setCurrentIndex(self.setting_combo.findData(LINE_LOSS))
        self.setting_combo.currentIndexChanged.connect(self.update_now)
        name, tip = AUTO_TIPS[self._is_pam4]
        self.automatic_box = QCheckBox(name)
        self.automatic_box.setChecked(True)
        set_tip(self.automatic_box, tip)
        self.automatic_box.toggled.connect(self.update_now)
        self.auto_ctle_box = QCheckBox("Auto CTLE")
        set_tip(self.auto_ctle_box, AUTO_CTLE_TIP)
        self.auto_ctle_box.toggled.connect(self.update_now)
        self.target_combo = make_target_combo(self._is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (link_label(QLabel("Setting"), self.setting_combo), self.setting_combo, self.automatic_box,
                       self.auto_ctle_box, link_label(QLabel("Target Error Rate"), self.target_combo), self.target_combo,
                       self.status):
            top.addWidget(widget)
        top.addWidget(self._make_progress(), stretch=1)

        smallest = "Smallest " if self._is_pam4 else ""
        self.plots, self.lines, self.points, self.markers, self.limit_lines, self.too_small = [], [], [], [], [], []
        for is_width, title in enumerate((f"{smallest}Eye Height", f"{smallest}Eye Width")):
            plot = Plot(title=title)
            plot.showGrid(x=True, y=True)
            plot.hideButtons()
            for side in ("left", "bottom"):
                plot.getAxis(side).enableAutoSIPrefix(False)
            self.lines.append(plot.plot(pen=pg.mkPen(_COLOR, width=2)))
            points = pg.ScatterPlotItem(size=8, pen=pg.mkPen(None), brush=pg.mkBrush(_COLOR), hoverable=True,
                                        hoverSize=12, tip=partial(self._point_tip, is_width=bool(is_width)))
            marker = pg.InfiniteLine(
                pen=pg.mkPen((200, 200, 200), style=Qt.DashLine), label="Current",
                labelOpts={"position": 0.95, "color": (200, 200, 200)},
            )
            limit_line = pg.InfiniteLine(
                angle=0, pen=pg.mkPen(_LIMIT_COLOR, style=Qt.DashLine), label="Limit",
                labelOpts={"position": 0.03, "color": _LIMIT_COLOR},
            )
            self.limit_lines.append(limit_line)
            for item in (points, marker, limit_line):
                item.hide()
                plot.addItem(item)
            self.plots.append(plot)
            self.points.append(points)
            self.markers.append(marker)
        self.plots[1].setXLink(self.plots[0])

        self.missing = explanation_label("")
        self.missing.setStyleSheet("font-weight: bold")
        self.missing.hide()
        self.summary = details_label()
        self.head = AnswerHead(self.parent(), "Parameter Sweep")
        set_tip(self.summary, OPENING_TIP)
        layout = QVBoxLayout(self)
        layout.addWidget(self.head)
        layout.addLayout(top)
        layout.addWidget(self.missing)
        for plot in self.plots:
            layout.addWidget(plot, stretch=1)
        layout.addWidget(self.summary)
        resize_within_screen(self, 840, 880, self.parent().screen())

    def _take_inputs(self):
        config, stage = self._config()
        setting, is_automatic = self.setting_combo.currentData(), self.automatic_box.isChecked()
        is_auto_ctle = setting != CTLE and self.auto_ctle_box.isChecked()
        stage = sweep_stage(setting, stage, is_auto_ctle)
        is_off = False
        if setting == CTLE or is_auto_ctle:
            present, config = config, self._search_config()
            is_off = present.reference_ctle is None and config.reference_ctle is not None
        menu = self._channel_menu()
        sweep = make_sweep(setting, config, menu.channel_config, menu.line_loss_db, menu.line_channel)
        if is_off and setting == CTLE:
            sweep = replace(sweep, current=None)
        key = None if sweep is None else (setting, *sweep_key(sweep, stage, is_automatic, is_auto_ctle))
        return _Inputs(setting, sweep, stage, is_automatic, is_auto_ctle, key, menu.line_rate)

    @staticmethod
    def _calculate(inputs, report):
        if inputs.sweep is None:
            return None
        return calculate_sweep(
            inputs.sweep, inputs.stage, inputs.is_automatic, TARGETS.values(), report, inputs.is_auto_ctle
        )

    # ---------- Drawing ----------

    def _draw(self):
        # The sweep of the CTLE sets it to every value.
        self.auto_ctle_box.setEnabled(self.setting_combo.currentData() != CTLE)
        self._units = units = self.parent().units.for_tab(self._is_pam4)
        target = TARGETS[self.target_combo.currentText()]
        for plot, name, unit, scale, line, limit in zip(
            self.plots, ("Height", "Width"), (units.voltage_unit, units.time_unit), (units.voltage_scale, units.time_scale),
            self.limit_lines, (units.limit_level, units.limit_ui),
        ):
            plot.getAxis("left").setScale(scale)
            plot.setLabel("left", name + unit)
            line.setValue(limit)
            line.setVisible(self.result is not None and limit > 0.0 and units.is_checked(target))
        has_result = self.result is not None
        for item in (*self.lines, *self.points, *self.markers):
            item.setVisible(has_result)
        sweep = None if self.inputs is None else self.inputs.sweep
        is_missing = self.inputs is not None and sweep is None
        set_explanation(self.missing, MISSING[self.inputs.setting] if is_missing else "")
        self.missing.setVisible(is_missing)
        self._shade(None)
        if not has_result:
            self.summary.clear()
            self.head.add_reading()
            self.head.show_answer(
                Answer(PLAIN, Phrase("This setting is not in use")) if is_missing else self._missing_answer()
            )
            return
        # While other settings are being calculated, the old result keeps its own value.
        latest = self._take_inputs()
        shown = latest if latest.key == self.inputs.key else self.inputs
        current = shown.sweep.current
        found, view = self.result[target], self._view(self.inputs.setting, sweep)
        openings, chosen = [point.opening for point in found], [point.ctle for point in found]
        for plot, line, points, marker, values in zip(
            self.plots, self.lines, self.points, self.markers,
            ([opening.height for opening in openings], [opening.width_ui for opening in openings]),
        ):
            line.setData(sweep.values, values)
            points.setData(sweep.values, values, data=chosen)
            marker.setVisible(current is not None)
            if current is not None:
                marker.setValue(current)
            plot.setLabel("bottom", view.axis(shown.line_rate))
            plot.setXRange(sweep.values[0], sweep.values[-1], padding=0.02)
            plot.setYRange(0.0, max(*values, 0.1) * 1.1, padding=0)
        self.head.show_answer(sweep_answer(view, found, current, target, units))
        self.head.add_reading(READING_TOO_SMALL if units.is_checked(target) else READING_CLOSED)
        self._shade([is_large_enough(opening, target, units) for opening in openings])
        self.summary.setText("\n".join(
            view.describe(found, current, self.inputs.stage, target, self.target_combo.currentText())
        ))

    def _shade(self, is_enough):
        """Color the ranges in which the eye is too small. is_enough has a value for each point, or is None."""
        for plot, area in self.too_small:
            plot.removeItem(area)
        self.too_small = []
        if is_enough is None:
            return
        values = np.asarray(self.inputs.sweep.values, dtype=float)
        middles = (values[1:] + values[:-1]) / 2
        margin = 0.02 * (values[-1] - values[0])
        edges = np.concatenate([[values[0] - margin], middles, [values[-1] + margin]])
        starts = [index for index, enough in enumerate(is_enough) if not enough and (index == 0 or is_enough[index - 1])]
        for start in starts:
            end = next((index for index in range(start, len(is_enough)) if is_enough[index]), len(is_enough))
            for plot in self.plots:
                area = pg.LinearRegionItem((edges[start], edges[end]), movable=False, brush=_TOO_SMALL_COLOR, pen=pg.mkPen(None))
                area.setZValue(-10)
                plot.addItem(area, ignoreBounds=True)
                self.too_small.append((plot, area))

    def _view(self, setting, sweep):
        return SweepView(setting, sweep, self._units)

    def _point_tip(self, x, y, data, is_width=False):
        return self._view(self.inputs.setting, self.inputs.sweep).point_tip(x, y, data, is_width)
