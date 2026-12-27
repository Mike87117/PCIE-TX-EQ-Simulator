"""Window for the unit of the results, the transmitter swing, and the smallest eye that is allowed at each data rate."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QComboBox, QDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from pcie_eq.gui.help_language import explanation_label, link_label, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.units import MAX_HEIGHT_MV, MAX_WIDTH_UI, RATES, SWING_LIMITS_MV
from pcie_eq.gui.value_edit import ValueEdit

__all__ = ["UnitsWindow"]

UNIT_NAMES = ("Relative (full level = 1)", "mV and ps")


class UnitsWindow(QDialog):
    """Non-modal window. Every change is used at once."""

    def __init__(self, main_window):
        super().__init__(main_window)
        self.setWindowTitle("Units and Eye Limits")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.unit_combo = QComboBox()
        self.unit_combo.addItems(UNIT_NAMES)
        set_tip(
            self.unit_combo,
            "Relative: voltages are parts of the full transmitter level, and times are parts of a UI.\n"
            "mV and ps: as on an oscilloscope. The program keeps this choice for the next start."
        )
        self.unit_combo.activated.connect(self._on_unit_chosen)
        self.swing_edit = ValueEdit()
        self.swing_edit.set_range(*SWING_LIMITS_MV, 0, "Differential, peak to peak. PCIe transmitters use about 800 to 1200 mV.")
        self.swing_edit.committed.connect(self._on_edited)
        form = QFormLayout()
        form.addRow(link_label(QLabel("Units"), self.unit_combo), self.unit_combo)
        form.addRow(link_label(QLabel("TX Swing (mV)"), self.swing_edit), self.swing_edit)

        grid = QGridLayout()
        for column, text in enumerate(("Data Rate", "Min. Eye Height (mV)", "Min. Eye Width (UI)")):
            grid.addWidget(QLabel(text), 0, column)
        self.limit_edits = {}
        for row, rate in enumerate(RATES, 1):
            height, width = ValueEdit(), ValueEdit()
            height.set_range(0.0, MAX_HEIGHT_MV, 1, "0 means no limit.")
            width.set_range(0.0, MAX_WIDTH_UI, 3, "0 means no limit.")
            grid.addWidget(QLabel(rate), row, 0)
            for column, edit in enumerate((height, width), 1):
                edit.committed.connect(self._on_edited)
                grid.addWidget(edit, row, column)
            self.limit_edits[rate] = height, width

        self.default_button = QPushButton("Reset to Defaults")
        self.default_button.setAutoDefault(False)  # Enter in a box must not press it.
        set_tip(self.default_button, "Use a swing of 800 mV and the published limits again. The unit stays.")
        self.default_button.clicked.connect(self._on_defaults)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.default_button)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["Units and Eye Limits"]))
        layout.addLayout(form)
        layout.addLayout(grid)
        layout.addLayout(buttons)
        layout.addStretch()
        self.resize(420, self.sizeHint().height())
        self.on_units_changed()

    def show_window(self):
        self.on_units_changed()
        self.show()
        self.raise_()
        self.activateWindow()

    def on_units_changed(self):
        """Show the values in use, for example after Undo."""
        units = self.parent().units
        self.unit_combo.setCurrentIndex(int(units.is_physical))
        self.swing_edit.show_value(f"{units.swing_mv:.0f}")
        for rate, (height, width) in self.limit_edits.items():
            height.show_value(f"{units.limits[rate][0]:.1f}")
            width.show_value(f"{units.limits[rate][1]:.3f}")

    def _on_unit_chosen(self, index):
        self.parent().units.use_physical(bool(index))
        self.parent().units.redraw()

    def _on_edited(self):
        units = self.parent().units
        if self.swing_edit.text() != self.swing_edit.shown:
            units.swing_mv = float(self.swing_edit.text())
        for rate, edits in self.limit_edits.items():
            # A box that was not changed keeps the exact value, which can come from a file.
            units.limits[rate] = tuple(
                float(edit.text()) if edit.text() != edit.shown else value for edit, value in zip(edits, units.limits[rate])
            )
        self._use()

    def _on_defaults(self):
        self.parent().units.restore_defaults()
        self._use()

    def _use(self):
        self.parent().undo_history.begin_step()
        self.parent().units.redraw()
