"""Density eye image and the View menu."""

import numpy as np
import pyqtgraph as pg

from pcie_eq.eye_density import DENSITY_COLORS, accumulate_eye_density, density_levels
from pcie_eq.gui.constants import EYE_UI, SPB
from pcie_eq.gui.help_language import set_tip
from pcie_eq.help_texts import MENU_TIPS

__all__ = ["DensityEyeImage", "build_view_menu"]

_COLORS = pg.ColorMap([0.0, 0.5, 1.0], DENSITY_COLORS)
_MAX_ROWS = 400


class DensityEyeImage(pg.ImageItem):
    """Eye diagram colored by how often the traces pass each point."""

    def __init__(self):
        super().__init__()
        table = _COLORS.getLookupTable(nPts=256, alpha=True)
        table[0] = 0
        self.setLookupTable(table)
        self.setZValue(-10)
        self.hide()
        self._traces = None

    def add_to(self, plot):
        plot.addItem(self)
        plot.getViewBox().sigResized.connect(self._on_resized)

    def show_traces(self, wave, starts, y_limit):
        self._traces = wave, starts, y_limit
        self._draw()
        self.show()

    def _row_count(self):
        """Rows are a little taller than a pixel. Otherwise shrinking the image could drop thin lines."""
        return int(np.clip(0.9 * self.getViewBox().height(), 1, _MAX_ROWS))

    def _on_resized(self):
        if self.isVisible() and self.image is not None and self.image.shape[1] != self._row_count():
            self._draw()

    def _draw(self):
        wave, starts, y_limit = self._traces
        length = EYE_UI * SPB
        density = accumulate_eye_density(wave, starts, length, y_limit, rows=self._row_count())
        self.setImage(density_levels(density), autoLevels=False, levels=(0, 255))
        self.setRect(0.0, -y_limit, (length - 1) / SPB, 2 * y_limit)


def build_view_menu(window):
    menu = window.menuBar().addMenu("&View")
    menu.setToolTipsVisible(True)
    action = menu.addAction("&Density Eye")
    action.setCheckable(True)
    action.setShortcut("Ctrl+D")
    set_tip(action, MENU_TIPS["Density Eye"])
    action.toggled.connect(window.on_density_eye_toggled)
    window.action_density_eye = action

    compare = menu.addAction("Compare &Presets...")
    compare.setShortcut("Ctrl+T")
    set_tip(compare, MENU_TIPS["Compare Presets"])
    compare.triggered.connect(window.on_compare_presets)
    window.action_compare_presets = compare

    search = menu.addAction("Find &Best Equalization...")
    search.setShortcut("Ctrl+B")
    set_tip(search, MENU_TIPS["Find Best Equalization"])
    search.triggered.connect(window.on_find_best_eq)
    window.action_find_best_eq = search

    statistical = menu.addAction("&Statistical Eye...")
    statistical.setShortcut("Ctrl+E")
    set_tip(statistical, MENU_TIPS["Statistical Eye"])
    statistical.triggered.connect(window.on_statistical_eye)
    window.action_statistical_eye = statistical

    settings = menu.addAction("Compare with &Reference...")
    settings.setShortcut("Ctrl+K")
    set_tip(settings, MENU_TIPS["Compare with Reference"])
    settings.triggered.connect(window.on_compare_settings)
    window.action_compare_settings = settings

    sweep = menu.addAction("Parameter S&weep...")
    sweep.setShortcut("Ctrl+G")
    set_tip(sweep, MENU_TIPS["Parameter Sweep"])
    sweep.triggered.connect(window.on_parameter_sweep)
    window.action_parameter_sweep = sweep

    rates = menu.addAction("Compare D&ata Rates...")
    rates.setShortcut("Ctrl+L")
    set_tip(rates, MENU_TIPS["Compare Data Rates"])
    rates.triggered.connect(window.on_compare_rates)
    window.action_compare_rates = rates

    tap_map = menu.addAction("TX Tap &Map...")
    tap_map.setShortcut("Ctrl+M")
    set_tip(tap_map, MENU_TIPS["TX Tap Map"])
    tap_map.triggered.connect(window.on_tap_map)
    window.action_tap_map = tap_map

    bursts = menu.addAction("PAM4 Error B&ursts...")
    bursts.setShortcut("Ctrl+U")
    set_tip(bursts, MENU_TIPS["PAM4 Error Bursts"])
    bursts.triggered.connect(window.on_error_bursts)
    window.action_error_bursts = bursts

    jitter = menu.addAction("&Jitter Breakdown...")
    jitter.setShortcut("Ctrl+J")
    set_tip(jitter, MENU_TIPS["Jitter Breakdown"])
    jitter.triggered.connect(window.on_jitter_breakdown)
    window.action_jitter_breakdown = jitter

    tdr = menu.addAction("Impedance Pro&file (TDR)...")
    tdr.setShortcut("Ctrl+P")
    set_tip(tdr, MENU_TIPS["Impedance Profile (TDR)"])
    tdr.triggered.connect(window.on_tdr)
    window.action_tdr = tdr

    menu.addSeparator()
    units = menu.addAction("U&nits and Eye Limits...")
    units.setShortcut("Ctrl+I")
    set_tip(units, MENU_TIPS["Units and Eye Limits"])
    units.triggered.connect(window.on_units)
    window.action_units = units
