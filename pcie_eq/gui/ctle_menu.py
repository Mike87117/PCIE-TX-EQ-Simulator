"""CTLE selector: the simplified CTLE with its boost, or the PCIe reference CTLE with its Adc."""

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from pcie_eq.reference_ctle import ADC_LIMITS_DB, REFERENCE_CTLE_RATES, ReferenceCtle, adc_range
from pcie_eq.gui.help_language import link_label, set_tip

__all__ = ["CTLE_BOOST_TIP", "CtleMenu", "DEFAULT_ADC_DB", "PCIE_REFERENCE", "SIMPLIFIED"]

# Names in settings files. The menu lists the types in this order.
SIMPLIFIED, PCIE_REFERENCE = "simplified", "pcie_reference"
_TYPES = (SIMPLIFIED, PCIE_REFERENCE)
# Valid at every data rate that has a reference CTLE.
DEFAULT_ADC_DB = -6
CTLE_BOOST_TIP = "Raises high frequencies, which the channel weakens most. Noise and crosstalk are raised too."


class CtleMenu(QWidget):
    """
    The CTLE type with the row that belongs to it. Exactly one of the two rows is visible.

    The boost row belongs to the tab. This class owns the type and Adc. The data rate of the
    channel menu decides which reference CTLE is used, and sync() has to follow its changes.
    """

    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, owner, boost_row, channel_menu):
        super().__init__()
        self._channel_menu = channel_menu

        self.combo = QComboBox()
        self.combo.addItems(["Simplified", "PCIe Reference"])
        set_tip(
            self.combo,
            "Simplified: a boost of high frequencies that you set freely. It does not depend on the data rate.\n"
            "PCIe Reference: the CTLE of the PCIe reference receiver at the data rate chosen above.\n"
            f"It is available for {', '.join(REFERENCE_CTLE_RATES)}."
        )
        label = QLabel("CTLE Type")
        label.setFixedWidth(120)
        combo_row = QHBoxLayout()
        combo_row.addWidget(link_label(label, self.combo))
        combo_row.addWidget(self.combo, stretch=1)

        self.adc_row = owner.make_slider("CTLE Adc (dB)", *ADC_LIMITS_DB, DEFAULT_ADC_DB)
        self.adc_row["slider"].setPageStep(1)
        set_tip(
            self.adc_row["slider"],
            "Gain at low frequencies, in steps of 1 dB. The gain near the Nyquist frequency hardly changes,\n"
            "so a lower value boosts high frequencies more, and the signal becomes smaller."
        )
        self.auto_button = QPushButton("Auto")
        self.auto_button.setFixedSize(60, 24)
        self.adc_row["layout"].addWidget(self.auto_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(combo_row)
        self.boost_widget, self.adc_widget = QWidget(), QWidget()
        for widget, row in ((self.boost_widget, boost_row), (self.adc_widget, self.adc_row)):
            row["layout"].setContentsMargins(0, 0, 0, 0)
            widget.setLayout(row["layout"])
            layout.addWidget(widget)

        self.sync()
        self.combo.currentIndexChanged.connect(self._on_changed)
        self.adc_row["slider"].valueChanged.connect(self._on_changed)
        self.adc_row["slider"].sliderReleased.connect(self.released)
        self.adc_row["edit"].committed.connect(self._on_edit)

    @property
    def is_reference(self):
        return _TYPES[self.combo.currentIndex()] == PCIE_REFERENCE

    @property
    def adc_db(self):
        return self.adc_row["slider"].value()

    def reference(self):
        """Return the reference CTLE for the pipeline. None means the simplified CTLE."""
        return ReferenceCtle(self._channel_menu.rate, self.adc_db) if self.is_reference else None

    def describe(self, boost):
        return f"PCIe, Adc {self.adc_db} dB" if self.is_reference else f"{boost:.3f}"

    def is_slider_down(self):
        return self.adc_row["slider"].isSliderDown()

    def set_adc(self, adc_db):
        self._set_silently(self.adc_row["slider"].setValue, adc_db)
        self.sync()

    def reset(self):
        """Return to the simplified CTLE."""
        self.restore_state((SIMPLIFIED, DEFAULT_ADC_DB))

    def state(self):
        """Return everything that restore_state() needs."""
        return _TYPES[self.combo.currentIndex()], self.adc_db

    def restore_state(self, state):
        """Use values from state(). The channel menu must already have the data rate that belongs to them."""
        ctle_type, adc_db = state
        self.sync()  # Sets the range of Adc for the data rate.
        self._set_silently(self.combo.setCurrentIndex, _TYPES.index(ctle_type))
        self.set_adc(adc_db)

    def sync(self):
        """Follow the data rate, and show the row of the selected type."""
        rate = self._channel_menu.rate
        is_available = rate in REFERENCE_CTLE_RATES
        if not is_available:
            self._set_silently(self.combo.setCurrentIndex, _TYPES.index(SIMPLIFIED))
        reference = _TYPES.index(PCIE_REFERENCE)
        self.combo.setItemText(reference, "PCIe Reference" + ("" if is_available else f" (none for {rate})"))
        self.combo.model().item(reference).setEnabled(is_available)
        # Without a reference CTLE, Adc is hidden and keeps any value. Undo must be able to restore it.
        lowest, highest = adc_range(rate) if is_available else ADC_LIMITS_DB
        self._set_silently(lambda limits: self.adc_row["slider"].setRange(*limits), (lowest, highest))
        self.adc_row["edit"].set_range(lowest, highest, 0)
        if not self.adc_row["edit"].is_being_typed():
            self.adc_row["edit"].show_value(str(self.adc_db))
        # Hide first. Two visible rows would make the controls taller for a moment.
        for widget, visible in sorted(
            ((self.boost_widget, not self.is_reference), (self.adc_widget, self.is_reference)), key=lambda row: row[1]
        ):
            widget.setVisible(visible)

    def _set_silently(self, setter, value):
        widgets = self.combo, self.adc_row["slider"]
        for widget in widgets:
            widget.blockSignals(True)
        try:
            setter(value)
        finally:
            for widget in widgets:
                widget.blockSignals(False)

    def _on_changed(self):
        self.sync()
        self.changed.emit()

    def _on_edit(self):
        try:
            self.adc_row["slider"].setValue(round(float(self.adc_row["edit"].text())))
        except ValueError:
            pass
        self.sync()
