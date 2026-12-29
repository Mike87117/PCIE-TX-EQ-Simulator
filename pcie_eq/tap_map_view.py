"""What the window of the TX tap map shows, without the drawing. The desktop program and the web page both use it."""

import numpy as np

from pcie_eq.models import NrzSimulationConfig
from pcie_eq.result_texts import no_negative_zero
from pcie_eq.tap_map import MAP_STEP

__all__ = ["BEST_COLOR", "CLOSED_COLOR", "CURRENT_COLOR", "HEIGHT_COLORS", "POINT_TIP", "TapMapView", "cell_index"]

# Dark for a small eye, light for a large one. Closed eyes are gray, which is not on this scale.
HEIGHT_COLORS = ((16, 42, 100), (42, 120, 214), (225, 240, 255))
CLOSED_COLOR = (70, 70, 70)
CURRENT_COLOR, BEST_COLOR = (255, 140, 0), (90, 220, 90)
POINT_TIP = "Move the mouse over the map to read a value."


def cell_index(cm1, cp1):
    """Return the column and the row of the cell at these taps."""
    return round(-cm1 / MAP_STEP), round(-cp1 / MAP_STEP)


def _format_taps(cm1, cp1):
    return no_negative_zero(f"C-1 {cm1:.3f}, C+1 {cp1:.3f}")


class TapMapView:
    """The MeasuredTaps of a map at a target error rate, in these units."""

    def __init__(self, measured, target, units):
        self._target, self._units = target, units
        self.cells = [item for item in measured if item.preset is None]
        self.presets = [item for item in measured if item.preset is not None]
        self.best = max(self.cells, key=self.height)

    def height(self, measured):
        return measured.openings[self._target].height

    def heights(self):
        """Return the height of each cell by its index, in the unit that is shown. It is not a number beyond the tap limits."""
        size = [max(cell_index(cell.cm1, cell.cp1)[axis] for cell in self.cells) + 1 for axis in (0, 1)]
        heights = np.full(size, np.nan)
        for cell in self.cells:
            heights[cell_index(cell.cm1, cell.cp1)] = self.height(cell)
        return heights * self._units.voltage_scale

    def largest(self, heights):
        """Return the end of the color scale."""
        return max(np.nanmax(heights), 1e-3 * self._units.voltage_scale)

    @staticmethod
    def preset_name(measured):
        return measured.preset if isinstance(measured.preset, str) else f"P{measured.preset}"

    def point_text(self, measured):
        name = "" if measured.preset is None else f"{self.preset_name(measured)}: "
        return f"{name}{_format_taps(measured.cm1, measured.cp1)}, height {self._units.voltage(self.height(measured))}"

    @staticmethod
    def taps_text(measured):
        return _format_taps(measured.cm1, measured.cp1)

    def height_text(self, measured):
        return self._units.voltage(self.height(measured))

    def cell_at(self, cm1, cp1):
        index = cell_index(cm1, cp1)
        return next((cell for cell in self.cells if cell_index(cell.cm1, cell.cp1) == index), None)

    def nearest_cell(self, cm1, cp1):
        """Return the cell for these taps, also right at the limit, where no cell has its middle. None: outside the map."""
        def distance(cell):
            return max(abs(cell.cm1 - cm1), abs(cell.cp1 - cp1))

        nearest = min(self.cells, key=distance)
        return nearest if distance(nearest) <= MAP_STEP else None

    def describe(self, config, stage, target_text, current):
        """Return the lines below the map. current are the present C-1 and C+1."""
        units, cells, largest = self._units, self.cells, self.height(self.best)
        lines = [f"Measured after: {stage}, at an error rate of {target_text}"]
        if largest > 0.0:
            near = sum(self.height(cell) >= 0.9 * largest for cell in cells)
            lines.append(
                f"Largest height: {units.voltage(largest)} at {_format_taps(self.best.cm1, self.best.cp1)}. "
                f"{near} of {len(cells)} cells reach at least 90% of it."
            )
            if units.limit_mv > 0.0 and units.is_checked(self._target):
                enough = sum(self.height(cell) >= units.limit_level for cell in cells)
                lines.append(
                    f"{enough} of {len(cells)} cells reach the limit of {units.voltage(units.limit_level)} at "
                    f"{units.rate}. The width is not checked here."
                )
        else:
            lines.append("The eye is closed everywhere on the map.")
        if self.presets:
            preset = max(self.presets, key=self.height)
            if self.height(preset) > 0.0:
                lines.append(f"Best preset: {self.preset_name(preset)}, {units.voltage(self.height(preset))}")
            else:
                lines.append("The eye is closed with every shown preset.")
        nearest = self.nearest_cell(*current)
        height = "" if nearest is None else f", {units.voltage(self.height(nearest))} in the nearest cell"
        lines.append(f"Current taps: {_format_taps(*current)}{height}")
        if not isinstance(config, NrzSimulationConfig):
            lines.append(no_negative_zero(f"C-2 stays at {config.cm2:.3f}. Presets with another C-2 are not shown."))
        return lines
