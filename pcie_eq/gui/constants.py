"""
Shared GUI Constants for PCIe TX/RX EQ Simulator.

Contains numeric display and simulation layout constants.
"""

BIT_COUNT = 512
SPB = 32
PLOT_BITS = 64
EYE_UI = 2
MAX_EYE_TRACES = 200
REALTIME_EYE_TRACES = 60
REALTIME_EYE_INTERVAL_MS = 50
PAM4_SYMBOL_COUNT = 512

__all__ = [
    "BIT_COUNT",
    "SPB",
    "PLOT_BITS",
    "EYE_UI",
    "MAX_EYE_TRACES",
    "REALTIME_EYE_TRACES",
    "REALTIME_EYE_INTERVAL_MS",
    "PAM4_SYMBOL_COUNT",
]

# Style of the TX and RX control groups on both tabs.
GROUP_BOX_STYLE = """
QGroupBox {
    font-weight: bold;
    border: 1px solid #b0b0b0;
    border-radius: 4px;
    margin-top: 8px;
    padding-top: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
}
"""
