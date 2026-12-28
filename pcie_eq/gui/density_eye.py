"""Density eye image and the View menu."""

import numpy as np
import pyqtgraph as pg

from pcie_eq.eye_density import accumulate_eye_density
from pcie_eq.gui.constants import EYE_UI, SPB
from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.help_texts import RATES_TIP, SWEEP_TIP

__all__ = ["DensityEyeImage", "build_view_menu"]

# One hue from dark to light. Zero is transparent, and the first step is already visible on black.
_COLORS = pg.ColorMap([0.0, 0.5, 1.0], [(20, 55, 130), (45, 135, 245), (240, 248, 255)])
# Brightness follows the logarithm of the count, so that rare traces stay visible.
_LOG_RANGE = 20.0
_MAX_ROWS = 400


def _brightness(density):
    """Map counts to 0..1. Any trace at all gives at least 1/255, the first visible color."""
    peak = density.max()
    if peak <= 0.0:
        return density
    level = np.log1p(_LOG_RANGE * density / peak) / np.log1p(_LOG_RANGE)
    return np.where(density > 0.0, np.maximum(level, 1.0 / 255.0), 0.0)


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
        levels = np.rint(_brightness(density) * 255).astype(np.uint8)
        self.setImage(levels, autoLevels=False, levels=(0, 255))
        self.setRect(0.0, -y_limit, (length - 1) / SPB, 2 * y_limit)


def build_view_menu(window):
    menu = window.menuBar().addMenu("&View")
    menu.setToolTipsVisible(True)
    action = menu.addAction("&Density Eye")
    action.setCheckable(True)
    action.setShortcut("Ctrl+D")
    set_tip(
        action,
        "Color both eye diagrams by how often the signal passes each point.\n"
        "Brighter means more often, on a logarithmic scale. The DFE view is not affected."
    )
    action.toggled.connect(window.on_density_eye_toggled)
    window.action_density_eye = action

    compare = menu.addAction("Compare &Presets...")
    compare.setShortcut("Ctrl+T")
    set_tip(compare, "Measure every TX preset of the shown tab with its current channel, noise, jitter and crosstalk.")
    compare.triggered.connect(window.on_compare_presets)
    window.action_compare_presets = compare

    search = menu.addAction("Find &Best Equalization...")
    search.setShortcut("Ctrl+B")
    set_tip(search, "Try every TX preset of the shown tab with every CTLE setting, and list the largest eyes.")
    search.triggered.connect(window.on_find_best_eq)
    window.action_find_best_eq = search

    statistical = menu.addAction("&Statistical Eye...")
    statistical.setShortcut("Ctrl+E")
    set_tip(statistical, "Calculate the eye of the shown tab at error rates that no short simulation can reach.")
    statistical.triggered.connect(window.on_statistical_eye)
    window.action_statistical_eye = statistical

    settings = menu.addAction("Compare with &Reference...")
    settings.setShortcut("Ctrl+K")
    set_tip(
        settings,
        "Keep the results of the shown tab as a reference, and compare them with the settings you try next."
    )
    settings.triggered.connect(window.on_compare_settings)
    window.action_compare_settings = settings

    sweep = menu.addAction("Parameter S&weep...")
    sweep.setShortcut("Ctrl+G")
    set_tip(sweep, SWEEP_TIP)
    sweep.triggered.connect(window.on_parameter_sweep)
    window.action_parameter_sweep = sweep

    rates = menu.addAction("Compare D&ata Rates...")
    rates.setShortcut("Ctrl+L")
    set_tip(rates, RATES_TIP)
    rates.triggered.connect(window.on_compare_rates)
    window.action_compare_rates = rates

    tap_map = menu.addAction("TX Tap &Map...")
    tap_map.setShortcut("Ctrl+M")
    set_tip(tap_map, "Show the statistical eye height of the shown tab for every combination of C-1 and C+1.")
    tap_map.triggered.connect(window.on_tap_map)
    window.action_tap_map = tap_map

    bursts = menu.addAction("PAM4 Error B&ursts...")
    bursts.setShortcut("Ctrl+U")
    set_tip(
        bursts,
        "Simulate millions of PAM4 symbols, to show how a wrong DFE decision causes more errors, "
        "and what precoding changes."
    )
    bursts.triggered.connect(window.on_error_bursts)
    window.action_error_bursts = bursts

    jitter = menu.addAction("&Jitter Breakdown...")
    jitter.setShortcut("Ctrl+J")
    set_tip(jitter, "Show how much of the eye width of the shown tab each type of jitter takes.")
    jitter.triggered.connect(window.on_jitter_breakdown)
    window.action_jitter_breakdown = jitter

    tdr = menu.addAction("Impedance Pro&file (TDR)...")
    tdr.setShortcut("Ctrl+P")
    set_tip(tdr, "Show the impedance along the channel of the shown tab, to find where the signal is reflected.")
    tdr.triggered.connect(window.on_tdr)
    window.action_tdr = tdr

    menu.addSeparator()
    units = menu.addAction("U&nits and Eye Limits...")
    units.setShortcut("Ctrl+I")
    set_tip(units, "Show results in mV and ps, and choose how large the eye must be at each data rate.")
    units.triggered.connect(window.on_units)
    window.action_units = units
