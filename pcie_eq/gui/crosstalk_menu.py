"""Crosstalk selector: none, far-end or near-end, with the strength."""

import numpy as np
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from pcie_eq.crosstalk import FAR_END, MAX_STRENGTH, NEAR_END, Crosstalk
from pcie_eq.gui.help_language import link_label, set_tip

__all__ = ["CROSSTALK_KINDS", "DEFAULT_STRENGTH", "NO_CROSSTALK", "CrosstalkMenu"]

NO_CROSSTALK = "none"
# Names in settings files. The menu lists them in this order.
CROSSTALK_KINDS = (NO_CROSSTALK, FAR_END, NEAR_END)
DEFAULT_STRENGTH = 0.02
_TITLES = ("None", "Far-end (FEXT)", "Near-end (NEXT)")


class CrosstalkMenu(QWidget):
    """The kind of crosstalk, with the strength below it. Without crosstalk, the strength is hidden and kept."""

    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, owner):
        super().__init__()
        self._strength = DEFAULT_STRENGTH

        self.combo = QComboBox()
        self.combo.addItems(_TITLES)
        set_tip(
            self.combo,
            "A neighboring lane sends its own random data at the same rate. Its transitions couple into this lane.\n"
            "Far-end: the crosstalk travels through the same channel as the signal, which weakens it.\n"
            "Near-end: it enters directly at the receiver, so a channel with more loss suffers more from it."
        )
        label = QLabel("Crosstalk")
        label.setFixedWidth(120)
        combo_row = QHBoxLayout()
        combo_row.addWidget(link_label(label, self.combo))
        combo_row.addWidget(self.combo, stretch=1)

        self.strength_row = owner.make_slider("Crosstalk Strength", 0, round(MAX_STRENGTH * 1000), 0)
        self.strength_row["edit"].set_range(0.0, MAX_STRENGTH, 3)
        set_tip(
            self.strength_row["slider"],
            "Height of the coupled pulse, as a part of the voltage step of the neighboring lane.\n"
            "The time between the lanes is always the worst one for the sampling point.\n"
            "CTLE amplifies crosstalk too, and DFE cannot remove it."
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(combo_row)
        self.strength_widget = QWidget()
        self.strength_row["layout"].setContentsMargins(0, 0, 0, 0)
        self.strength_widget.setLayout(self.strength_row["layout"])
        layout.addWidget(self.strength_widget)

        self._sync()
        self.combo.currentIndexChanged.connect(self._on_kind)
        self.strength_row["slider"].valueChanged.connect(self._on_slider)
        self.strength_row["slider"].sliderReleased.connect(self.released)
        self.strength_row["edit"].committed.connect(self._on_edit)

    def crosstalk(self):
        """Return the crosstalk for the pipeline, or None."""
        kind, strength = self.state()
        return None if kind == NO_CROSSTALK or strength == 0.0 else Crosstalk(kind, strength)

    def describe(self):
        kind, strength = self.state()
        return "None" if kind == NO_CROSSTALK else f"{self.combo.currentText()}, strength {strength:.3f}"

    def is_slider_down(self):
        return self.strength_row["slider"].isSliderDown()

    def reset(self):
        self.restore_state((NO_CROSSTALK, DEFAULT_STRENGTH))

    def state(self):
        """Return everything that restore_state() needs."""
        return CROSSTALK_KINDS[self.combo.currentIndex()], self._strength

    def restore_state(self, state):
        kind, self._strength = state
        self.combo.blockSignals(True)
        try:
            self.combo.setCurrentIndex(CROSSTALK_KINDS.index(kind))
        finally:
            self.combo.blockSignals(False)
        self._sync()

    def _sync(self):
        slider, edit = self.strength_row["slider"], self.strength_row["edit"]
        slider.blockSignals(True)
        try:
            slider.setValue(round(self._strength * 1000))
        finally:
            slider.blockSignals(False)
        if not edit.is_being_typed():
            edit.show_value(f"{self._strength:.3f}")
        self.strength_widget.setVisible(self.combo.currentIndex() > 0)

    def _on_kind(self):
        self._sync()
        self.changed.emit()

    def _on_slider(self, value):
        self._strength = value / 1000
        self._sync()
        self.changed.emit()

    def _on_edit(self):
        try:
            strength = float(np.clip(float(self.strength_row["edit"].text()), 0.0, MAX_STRENGTH))
        except ValueError:
            self._sync()
            return
        self._strength = strength
        self._sync()
        self.changed.emit()
