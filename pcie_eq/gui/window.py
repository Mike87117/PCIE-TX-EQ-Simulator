"""
PCIe TX/RX EQ Teaching Simulator GUI Window Module.

Contains PCIeTxEqSimulator main window class and associated GUI constants/helpers.
Source authority: main.py @ commit bb6f9d956f5d61201b8a134b1016437a6de5156e
"""

import numpy as np
from PyQt5.QtWidgets import QDialog, QMainWindow

from pcie_eq.gui.constants import (
    BIT_COUNT,
    SPB,
    PLOT_BITS,
    EYE_UI,
    MAX_EYE_TRACES,
    REALTIME_EYE_TRACES,
    REALTIME_EYE_INTERVAL_MS,
    PAM4_SYMBOL_COUNT,
)
from pcie_eq.gui.auto_hint import build_auto_hints
from pcie_eq.gui.density_eye import build_view_menu
from pcie_eq.gui.help_window import build_help_menu
from pcie_eq.gui.pam4_tab import build_pam4_tab
from pcie_eq.gui.compare_window import CompareWindow
from pcie_eq.gui.eq_search_window import EqSearchWindow
from pcie_eq.gui.error_burst_window import ErrorBurstWindow
from pcie_eq.gui.jitter_window import JitterWindow
from pcie_eq.gui.preset_table import PresetTable
from pcie_eq.gui.rate_window import RateWindow
from pcie_eq.gui.nrz_controller import NrzControllerMixin
from pcie_eq.gui.pam4_controller import Pam4ControllerMixin
from pcie_eq.gui.settings_file import SettingsFileMixin, build_file_menu
from pcie_eq.gui.statistical_window import StatisticalWindow
from pcie_eq.gui.sweep_window import SweepWindow
from pcie_eq.gui.tap_map_window import TapMapWindow
from pcie_eq.gui.parts_window import PartsWindow
from pcie_eq.gui.tdr_window import TdrWindow
from pcie_eq.gui.tool_buttons import ToolButton
from pcie_eq.gui.undo import UndoHistory, build_edit_menu
from pcie_eq.gui.units import Units
from pcie_eq.gui.units_window import UnitsWindow
from pcie_eq.gui.wheel_guard import WheelGuard
from pcie_eq.gui.window_helpers import WindowUiHelpersMixin
from pcie_eq.gui.random_data import pam4_symbols_from_random
from pcie_eq.help_texts import MENU_DETAILS, WINDOW_SETUP
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.gui.preset_debug import validate_gen6_presets
from pcie_eq.gui.window_state import initialize_window_state
from pcie_eq.gui.window_layout import build_main_window_ui

__all__ = [
    "BIT_COUNT",
    "SPB",
    "PLOT_BITS",
    "EYE_UI",
    "MAX_EYE_TRACES",
    "REALTIME_EYE_TRACES",
    "REALTIME_EYE_INTERVAL_MS",
    "PAM4_SYMBOL_COUNT",
    "pam4_symbols_from_random",
    "validate_gen6_presets",
    "PCIeTxEqSimulator",
]

# Every window starts from the same patterns and never touches the NumPy global RNG.
INITIAL_PATTERN_SEED = 7

DEFAULT_SIZE = (1280, 850)


# =========================
# Main GUI
# =========================

class PCIeTxEqSimulator(
    NrzControllerMixin,
    Pam4ControllerMixin,
    SettingsFileMixin,
    WindowUiHelpersMixin,
    QMainWindow,
):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("PCIe TX/RX EQ Teaching Simulator")
        self.resize(*DEFAULT_SIZE)

        self.pattern_rng = np.random.RandomState(INITIAL_PATTERN_SEED)
        initial_bits = generate_random_nrz_bits(BIT_COUNT, rng=self.pattern_rng)
        initialize_window_state(self, initial_bits, 2 * initial_bits - 1)

        self.units = Units(self)
        self.nrz_preset_table = PresetTable(
            self, "Compare NRZ Presets", False, self.compare_presets_now, self.apply_compared_preset,
            lambda: self.current_preset,
        )
        self.pam4_preset_table = PresetTable(
            self, "Compare PAM4 Presets", True, self.compare_pam4_presets_now, self.apply_compared_pam4_preset,
            lambda: self.gen6_preset_current,
        )
        self.nrz_statistical = StatisticalWindow(
            self, "NRZ Statistical Eye", False, lambda: (self.nrz_config(), self.nrz_rx_stage())
        )
        self.pam4_statistical = StatisticalWindow(
            self, "PAM4 Statistical Eye", True, lambda: (self.pam4_config(), self.pam4_rx_stage())
        )
        self.nrz_eq_search = EqSearchWindow(
            self, "Find Best NRZ Equalization", False, self.nrz_search_config, self.apply_found_eq,
            self.is_found_eq_in_use,
        )
        self.pam4_eq_search = EqSearchWindow(
            self, "Find Best PAM4 Equalization", True, self.pam4_search_config, self.apply_found_pam4_eq,
            self.is_found_pam4_eq_in_use,
        )
        self.nrz_compare = CompareWindow(
            self, "Compare NRZ Settings", False, lambda: (self.nrz_config(), self.nrz_rx_stage()),
            lambda state: self.undo_history.restore_tab(state, is_pam4=False),
        )
        self.pam4_compare = CompareWindow(
            self, "Compare PAM4 Settings", True, lambda: (self.pam4_config(), self.pam4_rx_stage()),
            lambda state: self.undo_history.restore_tab(state, is_pam4=True),
        )
        self.nrz_sweep = SweepWindow(
            self, "NRZ Parameter Sweep", False, lambda: (self.nrz_config(), self.nrz_rx_stage()),
            lambda: self.channel_menu, self.nrz_search_config,
        )
        self.pam4_sweep = SweepWindow(
            self, "PAM4 Parameter Sweep", True, lambda: (self.pam4_config(), self.pam4_rx_stage()),
            lambda: self.pam4_channel_menu, self.pam4_search_config,
        )
        self.nrz_tap_map = TapMapWindow(
            self, "NRZ TX Tap Map", False, lambda: (self.nrz_config(), self.nrz_rx_stage()),
            lambda: (self.cm1_current, self.cp1_current), self.apply_mapped_taps,
        )
        self.pam4_tap_map = TapMapWindow(
            self, "PAM4 TX Tap Map", True, lambda: (self.pam4_config(), self.pam4_rx_stage()),
            lambda: (self.pam4_cm1_current, self.pam4_cp1_current), self.apply_mapped_pam4_taps,
        )
        self.pam4_error_bursts = ErrorBurstWindow(self, "PAM4 Error Bursts", self.pam4_config)
        self.nrz_rates, self.pam4_rates = (
            RateWindow(
                self, is_pam4, lambda: (self.channel_menu, self.pam4_channel_menu), self.nrz_config, self.pam4_config,
                apply=(self.apply_found_rate, self.apply_found_pam4_rate),
                is_in_use=(self.is_found_eq_in_use, self.is_found_pam4_eq_in_use),
            )
            for is_pam4 in (False, True)
        )
        self.nrz_jitter = JitterWindow(
            self, "NRZ Jitter Breakdown", False, lambda: (self.nrz_config(), self.nrz_rx_stage())
        )
        self.pam4_jitter = JitterWindow(
            self, "PAM4 Jitter Breakdown", True, lambda: (self.pam4_config(), self.pam4_rx_stage())
        )
        self.nrz_tdr = TdrWindow(self, "NRZ Impedance Profile (TDR)", False, lambda: self.channel_menu)
        self.pam4_tdr = TdrWindow(self, "PAM4 Impedance Profile (TDR)", True, lambda: self.pam4_channel_menu)
        self.nrz_parts = PartsWindow(self, "NRZ Channel Parts", lambda: self.channel_menu)
        self.pam4_parts = PartsWindow(self, "PAM4 Channel Parts", lambda: self.pam4_channel_menu)
        self.units_window = UnitsWindow(self)
        self.undo_history = UndoHistory(self)
        self.init_ui()
        build_auto_hints(self)
        build_file_menu(self)
        build_edit_menu(self)
        build_view_menu(self)
        self.fill_tool_buttons()
        build_help_menu(self, self.screen_help())
        self.wheel_guard = WheelGuard(self)
        self.full_refresh()
        self.pam4_full_refresh()
        self.undo_history.start()

    # The unit of the first start, until the user chooses one.
    starts_with_mv = False
    # Whether the window of the sweep begins with the loss of the line, if there is one.
    sweeps_loss_first = False

    def plot_help(self, name, text):
        """The explanation of a plot, if the one of PLOT_TEXTS does not fit to this window."""
        return text

    def lesson_states(self):
        """The lessons that belong to the settings. This window has none."""
        return ()

    def restore_lessons(self, states):
        """Go back to lesson_states()."""

    def window_setup(self, name):
        """What to select for an analysis window."""
        return WINDOW_SETUP[name]

    def window_details(self, name):
        """How to use and read an analysis window, for the Feature Guide. None for another function."""
        return MENU_DETAILS.get(name)

    def window_example(self, _name, _is_pam4):
        """Return a function that uses settings with something to show in an analysis window, or None."""

    def init_ui(self):
        build_main_window_ui(self)

    def screen_help(self):
        """The sections of the Feature Guide about another arrangement of the tabs. None is the usual one."""

    def is_out_of_sight(self, _widget):
        """Whether a control cannot be reached, because it only belongs to another arrangement."""
        return False

    def fill_tool_buttons(self):
        """Put the functions of the View menu on the NRZ tab, each where it belongs."""
        self.tool_buttons = {}

        def button(action):
            tool = ToolButton(action)
            self.tool_buttons[tool.text()] = tool
            return tool

        for stage, actions in (
            ("tx", [self.action_compare_presets, self.action_tap_map]),
            ("channel", [self.action_tdr]),
            ("noise", [self.action_jitter_breakdown]),
            ("ctle", []),
            ("dfe", []),
        ):
            self.signal_chain.panels[stage].add_tools([button(action) for action in actions])
        grid = self.link_tools.layout()
        grid.addWidget(button(self.action_statistical_eye), 0, 0, 1, 2)
        for index, action in enumerate((
            self.action_find_best_eq, self.action_compare_settings, self.action_parameter_sweep, self.action_compare_rates,
        )):
            grid.addWidget(button(action), 1 + index // 2, index % 2)
        self.chain_column.fit()

    def closeEvent(self, event):
        if not self.confirm_close():
            event.ignore()
            return
        # An open window would otherwise outlive this one and keep the program running.
        for dialog in self.findChildren(QDialog):
            dialog.close()
        super().closeEvent(event)

    def after_redraw(self):
        """Every change of a setting ends in a redraw."""
        self.undo_history.record()
        for hint in self.auto_hints:
            hint.schedule_check()
        for window in (
            self.nrz_eq_search, self.pam4_eq_search, self.nrz_rates, self.pam4_rates, self.nrz_tdr, self.pam4_tdr,
            self.nrz_parts, self.pam4_parts,
        ):
            window.follow_settings()

    def on_density_eye_toggled(self, checked):
        self.density_eye = checked
        self.redraw_all()
        self.pam4_redraw_all()

    def on_compare_presets(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_preset_table if on_pam4 else self.nrz_preset_table).show_table()

    def on_find_best_eq(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_eq_search if on_pam4 else self.nrz_eq_search).show_window()

    def on_statistical_eye(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_statistical if on_pam4 else self.nrz_statistical).show_window()

    def on_compare_settings(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_compare if on_pam4 else self.nrz_compare).show_window()

    def on_parameter_sweep(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_sweep if on_pam4 else self.nrz_sweep).show_window()

    def on_compare_rates(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_rates if on_pam4 else self.nrz_rates).show_window()

    def on_tap_map(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_tap_map if on_pam4 else self.nrz_tap_map).show_window()

    def on_error_bursts(self):
        self.pam4_error_bursts.show_window()

    def on_jitter_breakdown(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_jitter if on_pam4 else self.nrz_jitter).show_window()

    def on_tdr(self):
        on_pam4 = self.tabs.currentWidget() is self.pam4_tab
        (self.pam4_tdr if on_pam4 else self.nrz_tdr).show_window()

    def on_units(self):
        self.units_window.show_window()

    def init_pam4_tab(self):
        build_pam4_tab(self)
