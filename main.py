"""
Main entry point for PCIe TX/RX EQ Simulator application.

Provides thin main() application launcher and backward compatibility re-exports.
"""

import sys
from PyQt5 import sip
from PyQt5.QtWidgets import QApplication

from pcie_eq.gui.error_dialog import ErrorReporter
from pcie_eq.gui.help_language import load_language
from pcie_eq.gui.overview import OverviewSimulator
from pcie_eq.gui.screen_fit import (
    center_on_screen, enable_display_scaling, resize_within_screen, use_interface_font,
)
from pcie_eq.gui.window import (
    DEFAULT_SIZE,
    PCIeTxEqSimulator,
    SPB,
    BIT_COUNT,
    PAM4_SYMBOL_COUNT,
)
from pcie_eq.tx_eq import (
    PCIE_PRESET_DB_TABLE,
    PCIE_GEN6_PRESET_TAP_TABLE,
    taps_to_db,
    calc_levels,
    db_to_taps,
    tx_fir,
    tx_eq_levels,
    constrain_gen6_taps,
    calc_gen6_levels,
    gen6_pam4_fir,
)
from pcie_eq.channel import simple_channel
from pcie_eq.rx_eq import (
    apply_ctle,
    apply_dfe,
    run_rx_pipeline,
)
from pcie_eq.metrics import (
    calc_pam4_eye_openings_at_phase,
    estimate_pam4_common_t_center_phase,
    calculate_pam4_eye_metrics,
    calculate_eye_metrics,
)
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation

__all__ = [
    "OverviewSimulator",
    "PCIeTxEqSimulator",
    "SPB",
    "BIT_COUNT",
    "PAM4_SYMBOL_COUNT",
    "main",
]


def main():
    enable_display_scaling()
    app = QApplication(sys.argv)
    use_interface_font()
    load_language()
    # "--old" starts the arrangement of the NRZ tab that was usual before the overview.
    win = PCIeTxEqSimulator() if "--old" in sys.argv else OverviewSimulator()
    resize_within_screen(win, *DEFAULT_SIZE)
    center_on_screen(win)
    win.show()
    errors = ErrorReporter(win)
    code = app.exec_()
    errors.remove()
    # Python could otherwise release the application first, and then crash while it releases the window.
    sip.delete(win)
    sys.exit(code)


if __name__ == "__main__":
    main()
