"""
Channel menu shared by the NRZ and PAM4 tabs.

The widget owns the channel model choice and the reflection settings. The
low-pass alpha stays with each tab's own slider and is passed in when needed.
"""

import math

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QDoubleValidator
from PyQt5.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.gui.constants import SPB
from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = ["LOWPASS", "LOSSLESS", "REFLECTION", "ChannelMenu", "build_reflection_channel"]

LOWPASS = "Low-pass"
LOSSLESS = "Lossless"
REFLECTION = "Low-pass + Reflection"

DEFAULT_STRENGTH = 0.2
DEFAULT_DELAY_UI = 3.0
_DELAY_STEPS_PER_UI = 4
# The low-pass response is cut where the remaining tail sums to less than this.
_TAIL = 1e-6
# np.convolve becomes about 50 times slower beyond roughly 10000 points, which freezes the
# sliders. This limit only matters for alpha below 0.0017; at 0.001 the lost tail is 0.03%.
_MAX_LOWPASS_LENGTH = 8192


def build_reflection_channel(alpha, strength, delay_samples):
    """Low-pass response h[k] = alpha * (1 - alpha)^k plus strength * h[k - delay_samples]."""
    length = min(math.ceil(math.log(_TAIL) / math.log1p(-alpha)), _MAX_LOWPASS_LENGTH)
    lowpass = [alpha * (1.0 - alpha) ** k for k in range(length)]
    values = lowpass + [0.0] * delay_samples
    for k, value in enumerate(lowpass):
        values[k + delay_samples] += strength * value
    source = ImpulseSourceConfig(source_type="user_defined", length=None, amplitude=None, values=tuple(values))
    return ChannelConfig(mode="impulse_response", impulse_source=source)


class ChannelMenu(QWidget):
    """Channel model selector with reflection strength and delay rows."""

    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, owner, alpha_row):
        super().__init__()
        self._alpha_row = alpha_row

        self.combo = QComboBox()
        self.combo.addItems([LOWPASS, LOSSLESS, REFLECTION])
        label = QLabel("Channel Model")
        label.setFixedWidth(120)
        combo_row = QHBoxLayout()
        combo_row.addWidget(label)
        combo_row.addWidget(self.combo)

        self.strength_row = owner.make_slider("Reflection", -500, 500, round(DEFAULT_STRENGTH * 1000))
        self.strength_row["edit"].setValidator(QDoubleValidator(-0.5, 0.5, 3, self))
        self.strength_row["slider"].setToolTip("Echo size relative to the main signal. Negative values invert the echo.")
        self.delay_row = owner.make_slider(
            "Refl. Delay (UI)", _DELAY_STEPS_PER_UI, 16 * _DELAY_STEPS_PER_UI, round(DEFAULT_DELAY_UI * _DELAY_STEPS_PER_UI)
        )
        self.delay_row["edit"].setValidator(QDoubleValidator(1.0, 16.0, 2, self))

        self.reflection_rows = QWidget()
        rows = QVBoxLayout(self.reflection_rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.addLayout(self.strength_row["layout"])
        rows.addLayout(self.delay_row["layout"])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(combo_row)
        layout.addWidget(self.reflection_rows)

        self._sync()
        self.combo.currentIndexChanged.connect(self._on_changed)
        for row, scale in ((self.strength_row, 1000), (self.delay_row, _DELAY_STEPS_PER_UI)):
            row["slider"].valueChanged.connect(self._on_changed)
            row["slider"].sliderReleased.connect(self.released)
            row["edit"].editingFinished.connect(lambda row=row, scale=scale: self._on_edit(row, scale))

    @property
    def model(self):
        return self.combo.currentText()

    @property
    def strength(self):
        return self.strength_row["slider"].value() / 1000

    @property
    def delay_ui(self):
        return self.delay_row["slider"].value() / _DELAY_STEPS_PER_UI

    def is_slider_down(self):
        return self.strength_row["slider"].isSliderDown() or self.delay_row["slider"].isSliderDown()

    def reset(self):
        """Return to the low-pass model and the default reflection settings."""
        self.combo.setCurrentText(LOWPASS)
        self.strength_row["slider"].setValue(round(DEFAULT_STRENGTH * 1000))
        self.delay_row["slider"].setValue(round(DEFAULT_DELAY_UI * _DELAY_STEPS_PER_UI))

    def channel_config(self, alpha):
        """Return the channel for the pipeline. None means the default low-pass model."""
        if self.model == LOSSLESS:
            return ChannelConfig(mode="none")
        if self.model == REFLECTION:
            return build_reflection_channel(alpha, self.strength, round(self.delay_ui * SPB))
        return None

    def describe(self, alpha):
        if self.model == LOSSLESS:
            return LOSSLESS
        if self.model == REFLECTION:
            return f"{alpha:.3f}, {self.strength:+.3f} @ {self.delay_ui:.2f} UI"
        return f"{alpha:.3f}"

    def _sync(self):
        self.strength_row["edit"].setText(f"{self.strength:.3f}")
        self.delay_row["edit"].setText(f"{self.delay_ui:.2f}")
        self.reflection_rows.setVisible(self.model == REFLECTION)
        for name in ("slider", "edit"):
            self._alpha_row[name].setEnabled(self.model != LOSSLESS)

    def _on_changed(self):
        self._sync()
        self.changed.emit()

    def _on_edit(self, row, scale):
        try:
            row["slider"].setValue(round(float(row["edit"].text()) * scale))
        except ValueError:
            pass
        self._sync()
