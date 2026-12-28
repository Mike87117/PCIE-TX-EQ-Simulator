"""Window with a color map of the statistical eye height over the transmitter taps C-1 and C+1."""

from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from pcie_eq.gui.help_language import english_tip, explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.keyed_window import KeyedWindow
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import TARGETS, make_target_combo
from pcie_eq.gui.value_edit import no_negative_zero
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.tap_map import MAP_STEP, calculate_tap_map, tap_map_key

__all__ = ["TapMapWindow"]

# Dark for a small eye, light for a large one. Closed eyes are gray, which is not on this scale.
_COLORS = pg.ColorMap([0.0, 0.5, 1.0], [(16, 42, 100), (42, 120, 214), (225, 240, 255)])
_CLOSED = (70, 70, 70)
_CURRENT, _BEST = (255, 140, 0), (90, 220, 90)
_CLICK_PIXELS = 9
_LEGEND = (
    f'<span style="color:rgb{_CURRENT}">✚</span> Current &nbsp; '
    f'<span style="color:rgb(0,150,0)">□</span> Largest height &nbsp; ○ Preset &nbsp; '
    f'<span style="color:rgb{_CLOSED}">■</span> Closed eye'
)


@dataclass(frozen=True)
class _Inputs:
    config: NrzSimulationConfig | Pam4SimulationConfig
    stage: str
    key: tuple


class TapMapWindow(KeyedWindow):
    """
    Follows the settings while it is open. A change of C-1 or C+1 only moves the mark at the current taps.

    inputs() returns (simulation config, stage name), current_taps() returns (C-1, C+1), and
    apply(measured) uses the MeasuredTaps that were clicked.
    """

    def __init__(self, main_window, title, is_pam4, inputs, current_taps, apply):
        super().__init__(main_window, title)
        self._is_pam4, self._config, self._current_taps, self._apply = is_pam4, inputs, current_taps, apply
        self._labels = []

    def _build(self):
        self.target_combo = make_target_combo(self._is_pam4)
        set_tip(self.target_combo, english_tip(self.target_combo).replace("Height and width are", "The height is"))
        self.target_combo.currentIndexChanged.connect(self._draw)
        self.status = QLabel()
        top = QHBoxLayout()
        for widget in (link_label(QLabel("Target Error Rate"), self.target_combo), self.target_combo, self.status):
            top.addWidget(widget)
        top.addWidget(self._make_progress(), stretch=1)

        self.plot = Plot(title="Smallest Eye Height" if self._is_pam4 else "Eye Height")
        self.plot.setLabel("bottom", "C-1")
        self.plot.setLabel("left", "C+1")
        self.plot.hideButtons()
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(False, False)
        for side in ("left", "bottom"):
            self.plot.getAxis(side).enableAutoSIPrefix(False)
        # The taps are negative. No equalization is in the lower left corner.
        self.plot.invertX(True)
        self.plot.invertY(True)
        self.image, self.closed_image = pg.ImageItem(), pg.ImageItem()
        self.closed_image.setLookupTable(np.array([_CLOSED, _CLOSED], dtype=np.uint8))
        self.presets = pg.ScatterPlotItem(size=9, pen=pg.mkPen("w", width=2), brush=pg.mkBrush(0, 0, 0, 160))
        self.best_mark = pg.ScatterPlotItem(size=22, symbol="s", pen=pg.mkPen(_BEST, width=3), brush=None)
        self.current_mark = pg.ScatterPlotItem(size=16, symbol="+", pen=pg.mkPen("k"), brush=pg.mkBrush(_CURRENT))
        self._items = (self.image, self.closed_image, self.presets, self.best_mark, self.current_mark)
        for item in self._items:
            item.hide()
            self.plot.addItem(item)
        self.color_bar = pg.ColorBarItem(values=(0.0, 1.0), colorMap=_COLORS, interactive=False, label="Height")
        self.color_bar.setImageItem(self.image, insert_in=self.plot.getPlotItem())
        self.plot.scene().sigMouseMoved.connect(self._on_mouse_moved)
        self.plot.scene().sigMouseClicked.connect(self._on_mouse_clicked)

        self.pointed = explanation_label("")
        self.legend = QLabel(_LEGEND + ("" if self._is_pam4 else " &nbsp; Black: beyond the tap limits"))
        self.summary = QLabel()
        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["TX Tap Map"]))
        layout.addLayout(top)
        layout.addWidget(self.plot, stretch=1)
        for label in (self.legend, self.pointed, self.summary):
            layout.addWidget(label)
        self._show_range(16, 13)
        self._units = self.parent().units.for_tab(self._is_pam4)
        self._point_at(None)
        resize_within_screen(self, 760, 780, self.parent().screen())

    def _take_inputs(self):
        config, stage = self._config()
        return _Inputs(config, stage, tap_map_key(config, stage))

    @staticmethod
    def _calculate(inputs, report):
        return calculate_tap_map(inputs.config, inputs.stage, TARGETS.values(), report)

    # ---------- Drawing ----------

    def _height(self, measured):
        return measured.openings[TARGETS[self.target_combo.currentText()]].height

    def _draw(self):
        self._units = units = self.parent().units.for_tab(self._is_pam4)
        for item in self._items:
            item.setVisible(self.result is not None)
        for label in self._labels:
            self.plot.removeItem(label)
        self._labels = []
        self._point_at(None)
        if self.result is None:
            self.summary.setText("")
            return
        cells = [measured for measured in self.result if measured.preset is None]
        presets = [measured for measured in self.result if measured.preset is not None]
        heights = np.full([round(-min(getattr(cell, tap) for cell in cells) / MAP_STEP) + 1 for tap in ("cm1", "cp1")], np.nan)
        for cell in cells:
            heights[self._index(cell.cm1, cell.cp1)] = self._height(cell)
        heights = heights * units.voltage_scale
        largest = max(np.nanmax(heights), 1e-3 * units.voltage_scale)
        self.color_bar.getAxis("left").setLabel(f"Height{units.voltage_unit}")
        self.image.setImage(np.where(heights > 0.0, heights, np.nan), autoLevels=False)
        self.color_bar.setLevels((0.0, largest))
        self.closed_image.setImage(np.where(heights == 0.0, 0.5, np.nan), autoLevels=False, levels=(0.0, 1.0))
        for image in (self.image, self.closed_image):
            # Backwards, because the taps are negative.
            image.setRect(MAP_STEP / 2, MAP_STEP / 2, *(-MAP_STEP * size for size in heights.shape))
        self._show_range(*heights.shape)

        self.presets.setData([preset.cm1 for preset in presets], [preset.cp1 for preset in presets])
        for preset in presets:
            label = pg.TextItem(self._preset_name(preset), color="w", anchor=(-0.2, 0.5), fill=(0, 0, 0, 150))
            label.setPos(preset.cm1, preset.cp1)
            self.plot.addItem(label)
            self._labels.append(label)
        best = max(cells, key=self._height)
        self.best_mark.setData([best.cm1], [best.cp1])
        self.best_mark.setVisible(self._height(best) > 0.0)
        current = self._current_taps()
        self.current_mark.setData([current[0]], [current[1]])
        self.summary.setText(self._describe(cells, presets, best, current))

    def _show_range(self, columns, rows):
        self.plot.setXRange(MAP_STEP / 2, MAP_STEP * (0.5 - columns), padding=0.01)
        self.plot.setYRange(MAP_STEP / 2, MAP_STEP * (0.5 - rows), padding=0.01)

    @staticmethod
    def _index(cm1, cp1):
        return round(-cm1 / MAP_STEP), round(-cp1 / MAP_STEP)

    def _describe(self, cells, presets, best, current):
        lines = [f"Measured after: {self.inputs.stage}, at an error rate of {self.target_combo.currentText()}"]
        largest = self._height(best)
        if largest > 0.0:
            near = sum(self._height(cell) >= 0.9 * largest for cell in cells)
            lines.append(
                f"Largest height: {self._units.voltage(largest)} at {_format_taps(best.cm1, best.cp1)}. "
                f"{near} of {len(cells)} cells reach at least 90% of it."
            )
            if self._units.limit_mv > 0.0 and self._units.is_checked(TARGETS[self.target_combo.currentText()]):
                enough = sum(self._height(cell) >= self._units.limit_level for cell in cells)
                lines.append(
                    f"{enough} of {len(cells)} cells reach the limit of {self._units.voltage(self._units.limit_level)} at "
                    f"{self._units.rate}. The width is not checked here."
                )
        else:
            lines.append("The eye is closed everywhere on the map.")
        if presets:
            preset = max(presets, key=self._height)
            if self._height(preset) > 0.0:
                lines.append(f"Best preset: {self._preset_name(preset)}, {self._units.voltage(self._height(preset))}")
            else:
                lines.append("The eye is closed with every shown preset.")
        nearest = next((cell for cell in cells if self._index(cell.cm1, cell.cp1) == self._index(*current)), None)
        height = "" if nearest is None else f", {self._units.voltage(self._height(nearest))} in this cell"
        lines.append(f"Current taps: {_format_taps(*current)}{height}")
        if isinstance(self.inputs.config, Pam4SimulationConfig):
            lines.append(no_negative_zero(
                f"C-2 stays at {self.inputs.config.cm2:.3f}. Presets with another C-2 are not shown."
            ))
        return "\n".join(lines)

    def _preset_name(self, measured):
        return measured.preset if self._is_pam4 else f"P{measured.preset}"

    # ---------- Mouse ----------

    def _measured_at(self, position):
        """The preset mark or the cell at a position in the scene, or None."""
        view = self.plot.getPlotItem().vb
        if self.result is None or not view.sceneBoundingRect().contains(position):
            return None

        def distance(preset):
            offset = view.mapViewToScene(QPointF(preset.cm1, preset.cp1)) - position
            return np.hypot(offset.x(), offset.y())

        preset = min((item for item in self.result if item.preset is not None), key=distance, default=None)
        if preset is not None and distance(preset) <= _CLICK_PIXELS:
            return preset
        point = view.mapSceneToView(position)
        index = self._index(point.x(), point.y())
        return next((
            cell for cell in self.result if cell.preset is None and self._index(cell.cm1, cell.cp1) == index
        ), None)

    def _point_at(self, measured):
        if measured is None:
            set_explanation(self.pointed, "Move the mouse over the map to read a value.")
            return
        name = "" if measured.preset is None else f"{self._preset_name(measured)}: "
        set_explanation(
            self.pointed,
            f"{name}{_format_taps(measured.cm1, measured.cp1)}, height {self._units.voltage(self._height(measured))}"
        )

    def _on_mouse_moved(self, position):
        self._point_at(self._measured_at(position))

    def _on_mouse_clicked(self, event):
        measured = self._measured_at(event.scenePos())
        # The receiver settings of an old map do not fit the present settings.
        if event.button() != Qt.LeftButton or measured is None or not self.has_result_for(self._take_inputs()):
            return
        self._apply(measured)
        self._point_at(measured)


def _format_taps(cm1, cp1):
    return no_negative_zero(f"C-1 {cm1:.3f}, C+1 {cp1:.3f}")
