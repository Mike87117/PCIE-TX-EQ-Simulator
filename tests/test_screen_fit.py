"""The window must stay usable on small screens and with Windows display scaling."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PyQt5.QtCore import QRect
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication, QWidget

from main import PCIeTxEqSimulator
from pcie_eq.gui.plot import Plot
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.status_panel import SMALLEST_PX, VALUE_PX, StatusPanel


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


class FakeScreen:
    def __init__(self, width, height):
        self.area = QRect(0, 0, width, height)

    def availableGeometry(self):
        return self.area


@pytest.mark.parametrize("screen", [(1366, 728), (1280, 680), (1024, 728)])
def test_window_is_limited_to_a_small_screen(qapp, screen):
    window = QWidget()
    resize_within_screen(window, 1280, 850, FakeScreen(*screen))
    assert window.width() < screen[0]
    assert window.height() < screen[1] - 16  # The title bar needs space too.


def test_window_keeps_its_size_on_a_large_screen(qapp):
    window = QWidget()
    resize_within_screen(window, 1280, 850, FakeScreen(1920, 1040))
    assert (window.width(), window.height()) == (1280, 850)


@pytest.mark.parametrize("scale", ["1.25", "1.5", "2"])
def test_display_scaling_is_used_exactly(scale):
    """Without the settings Qt ignores the factor of the display, or rounds 1.5 to 2."""
    code = (
        "from pcie_eq.gui.screen_fit import enable_display_scaling\n"
        "from PyQt5.QtWidgets import QApplication, QWidget\n"
        "enable_display_scaling(); app = QApplication([]); print(QWidget().devicePixelRatioF())\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
        cwd=Path(__file__).parents[1], env={**os.environ, "QT_SCREEN_SCALE_FACTORS": scale},
    )
    assert result.returncode == 0, result.stderr
    assert float(result.stdout) == float(scale)


def test_every_control_uses_the_font_of_the_interface():
    """Qt uses an old font for most controls, but the font of the Windows interface for tooltips."""
    code = (
        "from pcie_eq.gui.screen_fit import use_interface_font\n"
        "from PyQt5.QtGui import QFont\n"
        "from PyQt5.QtWidgets import QApplication, QLabel, QPushButton, QTableWidget, QToolTip\n"
        "app = QApplication([]); QToolTip.setFont(QFont('Interface', 13)); use_interface_font()\n"
        "from pcie_eq.gui.help_language import explanation_label\n"
        "widgets = QLabel(), QPushButton(), QTableWidget(), explanation_label('Text')\n"
        "print({(item.font().family(), item.font().pointSize()) for item in widgets})\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=Path(__file__).parents[1],
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "{('Interface', 13)}"


def _panel(qapp, width):
    panel = StatusPanel()
    for (row, column), (label, value) in panel.items.items():
        label.setText("Label:")
        value.setText("0.000 / 0.000" if column else "0.080")
    panel.resize(width, 100)
    panel.show()
    for _ in range(5):
        qapp.processEvents()
    return panel


def test_status_text_shrinks_to_fit_and_grows_back(qapp):
    panel = _panel(qapp, 5000)
    assert panel._value_px == VALUE_PX
    full = panel._needed_width(VALUE_PX)
    panel.resize(full - 1, 100)
    qapp.processEvents()
    assert SMALLEST_PX <= panel._value_px < VALUE_PX
    assert panel._needed_width(panel._value_px) <= panel.width()
    panel.resize(full, 100)
    qapp.processEvents()
    assert panel._value_px == VALUE_PX


def test_longer_status_text_shrinks_instead_of_widening(qapp):
    panel = _panel(qapp, 5000)
    panel.resize(panel._needed_width(VALUE_PX), 100)
    qapp.processEvents()
    minimum = panel.minimumWidth()
    panel.items[(0, 0)][1].setText("0.080, +0.200")
    for _ in range(5):
        qapp.processEvents()
    assert panel._value_px < VALUE_PX
    assert panel.minimumWidth() == minimum


def test_long_status_text_does_not_widen_the_window(qapp):
    window = PCIeTxEqSimulator()
    try:
        window.show()
        qapp.processEvents()
        before = window.minimumSizeHint().width()
        window.preset_combo.setCurrentText("Preset 10")
        window.channel_menu.combo.setCurrentText("Low-pass + Reflection")
        for _ in range(5):
            qapp.processEvents()
        assert window.minimumSizeHint().width() == before
    finally:
        window.close()


@pytest.mark.parametrize("name", ["wave", "pam4_wave"])
def test_legend_does_not_cover_the_title(qapp, name):
    window = PCIeTxEqSimulator()
    try:
        window.show()
        window.tabs.setCurrentIndex(0 if name == "wave" else 1)
        window.rx_view_combo.setCurrentText("CTLE")
        window.pam4_rx_view_combo.setCurrentText("CTLE")
        title = getattr(window, f"{name}_plot").plotItem.titleLabel
        legend = getattr(window, f"{name}_legend")
        for _ in range(5):
            qapp.processEvents()
        text = title.item.mapRectToScene(title.item.boundingRect())
        # The offscreen platform draws very wide text, so compare the sides and not the exact gap.
        assert text.left() < title.sceneBoundingRect().left() + 5
        assert legend.sceneBoundingRect().right() > title.sceneBoundingRect().right() - 20
    finally:
        window.close()


def test_the_label_below_a_plot_does_not_touch_its_edge(qapp):
    plot = Plot()
    try:
        font = QFont(qapp.font())
        font.setPixelSize(15)
        label = plot.getAxis("bottom").label
        label.setFont(font)
        plot.setLabel("bottom", "Sampling Point")
        plot.resize(400, 300)
        plot.show()
        for _ in range(5):
            qapp.processEvents()
        text = label.mapRectToScene(label.boundingRect()).bottom() - label.document().documentMargin()
        assert text <= plot.height() - 2
    finally:
        plot.close()
