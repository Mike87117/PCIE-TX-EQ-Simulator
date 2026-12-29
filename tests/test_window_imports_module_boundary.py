"""
Module boundary and import surface tests for pcie_eq.gui.window module.

Verifies:
1. window.py import surface matches the strict allowlist (AST check).
2. window.__all__ and re-exported symbol identities remain intact.
3. main.PCIeTxEqSimulator, pcie_eq.gui.PCIeTxEqSimulator, and window.PCIeTxEqSimulator are the exact same class object.
4. PCIeTxEqSimulator MRO matches exact prefix [:5].
5. Initial window bits and symbols shape, memory non-sharing, and static SHA-256 fingerprints match expected baseline.
"""

import ast
import hashlib
import pathlib
import numpy as np
from PyQt5.QtWidgets import QApplication

import main
import pcie_eq.gui
from pcie_eq.gui import window
from pcie_eq.gui import constants as gui_constants
from pcie_eq.gui.random_data import (
    pam4_symbols_from_random as source_pam4_symbols_from_random,
)
from pcie_eq.gui.preset_debug import (
    validate_gen6_presets as source_validate_gen6_presets,
)
from pcie_eq.gui.nrz_controller import NrzControllerMixin
from pcie_eq.gui.pam4_controller import Pam4ControllerMixin
from pcie_eq.gui.settings_file import SettingsFileMixin
from pcie_eq.gui.window_helpers import WindowUiHelpersMixin
from PyQt5.QtWidgets import QMainWindow


EXPECTED_WINDOW_ALL = [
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

CONSTANT_NAMES = [
    "BIT_COUNT",
    "SPB",
    "PLOT_BITS",
    "EYE_UI",
    "MAX_EYE_TRACES",
    "REALTIME_EYE_TRACES",
    "REALTIME_EYE_INTERVAL_MS",
    "PAM4_SYMBOL_COUNT",
]


def test_window_import_surface_ast_allowlist():
    """AST check verifying pcie_eq/gui/window.py import surface matches the exact allowlist."""
    win_path = pathlib.Path("pcie_eq/gui/window.py")
    tree = ast.parse(win_path.read_text(encoding="utf-8"))

    imports = []
    from_imports = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((alias.name, alias.asname))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                from_imports.append((node.module, alias.name))

    # Exact expected imports
    assert imports == [("numpy", "np")]

    expected_from_imports = {
        ("PyQt5.QtWidgets", "QDialog"),
        ("PyQt5.QtWidgets", "QMainWindow"),
        ("pcie_eq.gui.constants", "BIT_COUNT"),
        ("pcie_eq.gui.constants", "SPB"),
        ("pcie_eq.gui.constants", "PLOT_BITS"),
        ("pcie_eq.gui.constants", "EYE_UI"),
        ("pcie_eq.gui.constants", "MAX_EYE_TRACES"),
        ("pcie_eq.gui.constants", "REALTIME_EYE_TRACES"),
        ("pcie_eq.gui.constants", "REALTIME_EYE_INTERVAL_MS"),
        ("pcie_eq.gui.constants", "PAM4_SYMBOL_COUNT"),
        ("pcie_eq.gui.pam4_tab", "build_pam4_tab"),
        ("pcie_eq.gui.nrz_controller", "NrzControllerMixin"),
        ("pcie_eq.gui.pam4_controller", "Pam4ControllerMixin"),
        ("pcie_eq.gui.auto_hint", "build_auto_hints"),
        ("pcie_eq.gui.density_eye", "build_view_menu"),
        ("pcie_eq.gui.tool_buttons", "ToolButton"),
        ("pcie_eq.gui.undo", "UndoHistory"),
        ("pcie_eq.gui.undo", "build_edit_menu"),
        ("pcie_eq.gui.units", "Units"),
        ("pcie_eq.gui.units_window", "UnitsWindow"),
        ("pcie_eq.gui.wheel_guard", "WheelGuard"),
        ("pcie_eq.gui.compare_window", "CompareWindow"),
        ("pcie_eq.gui.eq_search_window", "EqSearchWindow"),
        ("pcie_eq.gui.error_burst_window", "ErrorBurstWindow"),
        ("pcie_eq.gui.jitter_window", "JitterWindow"),
        ("pcie_eq.gui.preset_table", "PresetTable"),
        ("pcie_eq.gui.rate_window", "RateWindow"),
        ("pcie_eq.gui.help_window", "build_help_menu"),
        ("pcie_eq.gui.settings_file", "SettingsFileMixin"),
        ("pcie_eq.gui.settings_file", "build_file_menu"),
        ("pcie_eq.gui.statistical_window", "StatisticalWindow"),
        ("pcie_eq.gui.sweep_window", "SweepWindow"),
        ("pcie_eq.gui.tap_map_window", "TapMapWindow"),
        ("pcie_eq.gui.parts_window", "PartsWindow"),
        ("pcie_eq.gui.tdr_window", "TdrWindow"),
        ("pcie_eq.gui.window_helpers", "WindowUiHelpersMixin"),
        ("pcie_eq.gui.random_data", "pam4_symbols_from_random"),
        ("pcie_eq.help_texts", "MENU_DETAILS"),
        ("pcie_eq.help_texts", "WINDOW_SETUP"),
        ("pcie_eq.patterns", "generate_random_nrz_bits"),
        ("pcie_eq.gui.preset_debug", "validate_gen6_presets"),
        ("pcie_eq.gui.window_state", "initialize_window_state"),
        ("pcie_eq.gui.window_layout", "build_main_window_ui"),
    }

    assert set(from_imports) == expected_from_imports
    assert len(from_imports) == len(expected_from_imports)


def test_window_all_and_reexport_identities():
    """Verify window.__all__ and re-export symbol identities match source modules."""
    assert window.__all__ == EXPECTED_WINDOW_ALL

    for symbol_name in EXPECTED_WINDOW_ALL:
        assert hasattr(window, symbol_name), f"window module missing re-exported symbol: {symbol_name}"

    for name in CONSTANT_NAMES:
        assert getattr(window, name) is getattr(gui_constants, name)

    assert window.pam4_symbols_from_random is source_pam4_symbols_from_random
    assert window.validate_gen6_presets is source_validate_gen6_presets


def test_pcie_tx_eq_simulator_class_identity_and_mro():
    """Verify class identity across main, pcie_eq.gui, and window, and verify exact MRO [:5]."""
    assert main.PCIeTxEqSimulator is window.PCIeTxEqSimulator
    assert pcie_eq.gui.PCIeTxEqSimulator is window.PCIeTxEqSimulator

    assert window.PCIeTxEqSimulator.__mro__[:6] == (
        window.PCIeTxEqSimulator,
        NrzControllerMixin,
        Pam4ControllerMixin,
        SettingsFileMixin,
        WindowUiHelpersMixin,
        QMainWindow,
    )


def test_bits_and_symbols_fingerprints():
    """Verify array properties and static raw-byte SHA-256 fingerprints for the initial window bits and symbols."""
    app = QApplication.instance() or QApplication([])  # noqa: F841 - keep a reference alive
    win = window.PCIeTxEqSimulator()
    win.close()
    assert win.bits.ndim == 1
    assert win.symbols.ndim == 1
    assert win.bits.shape == (gui_constants.BIT_COUNT,)
    assert win.symbols.shape == (gui_constants.BIT_COUNT,)
    assert np.issubdtype(win.bits.dtype, np.integer)
    assert np.issubdtype(win.symbols.dtype, np.integer)
    assert win.symbols.dtype == win.bits.dtype
    assert np.array_equal(win.symbols, 2 * win.bits - 1)
    assert win.bits is not win.symbols
    assert not np.shares_memory(win.bits, win.symbols)

    bits_bytes = np.ascontiguousarray(win.bits).tobytes()
    bits_sha = hashlib.sha256(bits_bytes).hexdigest()
    if win.bits.dtype == np.int32:
        expected_bits_sha = "aac8c321ab4dc0aa718baa06e8c2d4ba106110ca10b265decb78637cf3195285"
    else:
        expected_bits_sha = "2493782381dbfd8df3986df590e95feeb0fa20afa76105f5d1a2b38a559f5392"
    assert bits_sha == expected_bits_sha, f"bits SHA mismatch: got {bits_sha}, expected {expected_bits_sha}"

    symbols_bytes = np.ascontiguousarray(win.symbols).tobytes()
    symbols_sha = hashlib.sha256(symbols_bytes).hexdigest()
    if win.symbols.dtype == np.int32:
        expected_symbols_sha = "35d846fbff0bdf1e22005844f6a5e08ace72e2be951bbd439745e064464ebb1a"
    else:
        expected_symbols_sha = "3ea421d4936ab544f825032d24ee5a164fc656bb66cc362a3c81e208d2c1d091"
    assert symbols_sha == expected_symbols_sha, f"symbols SHA mismatch: got {symbols_sha}, expected {expected_symbols_sha}"
