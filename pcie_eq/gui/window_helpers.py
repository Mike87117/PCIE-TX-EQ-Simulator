"""
Shared Window UI Helpers Mixin for PCIe TX/RX EQ Simulator.

Provides common UI widget creation and silent synchronization helper methods.
"""

from contextlib import contextmanager
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QSlider
from PyQt5.QtCore import Qt

from pcie_eq.gui.help_language import link_label
from pcie_eq.gui.value_edit import ValueEdit

__all__ = ["WindowUiHelpersMixin"]


class WindowUiHelpersMixin:
    """
    Mixin providing common UI widget creation, layout construction, and
    signal-silent control synchronization helper methods for PCIeTxEqSimulator.
    """

    def make_slider(self, name, minimum, maximum, value):
        layout = QHBoxLayout()

        name_label = QLabel(name)
        name_label.setFixedWidth(120)

        slider = QSlider(Qt.Horizontal)
        slider.setMinimum(minimum)
        slider.setMaximum(maximum)
        slider.setValue(value)

        value_edit = ValueEdit()
        value_edit.setFixedWidth(80)
        value_edit.setAlignment(Qt.AlignRight)

        layout.addWidget(link_label(name_label, slider))
        layout.addWidget(slider)
        layout.addWidget(value_edit)

        return {
            "layout": layout,
            "slider": slider,
            "edit": value_edit
        }

    def slider_value(self, row, value):
        """
        Return the exact value if its slider did not move, or else the value of the slider.

        A slider has only three decimals, so the others would lose their fourth one when one of them moves.
        """
        position = row["slider"].value()
        return value if position == round(value * 1000) else position / 1000

    @contextmanager
    def wait_cursor(self):
        """Show that the window does not react during a calculation of a second or more."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            yield
        finally:
            QApplication.restoreOverrideCursor()

    @contextmanager
    def ui_sync(self):
        if self.syncing_ui:
            yield False
            return
        self.syncing_ui = True
        try:
            yield True
        finally:
            self.syncing_ui = False

    def set_slider_value_silent(self, slider, value):
        slider.blockSignals(True)
        try:
            slider.setValue(value)
        finally:
            slider.blockSignals(False)

    def set_edit_text_silent(self, edit, text):
        edit.blockSignals(True)
        try:
            if isinstance(edit, ValueEdit):
                edit.show_value(text)
            else:
                edit.setText(text)
        finally:
            edit.blockSignals(False)
