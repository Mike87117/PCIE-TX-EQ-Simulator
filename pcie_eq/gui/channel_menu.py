"""
Channel menu shared by the NRZ and PAM4 tabs.

The widget owns the channel model choice and the reflection settings. The
low-pass alpha stays with each tab's own slider and is passed in when needed.
"""

import math
import os

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QDoubleValidator
from PyQt5.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget
)

from pcie_eq.channel_config import ChannelConfig
from pcie_eq.gui.channel_chart import ChannelChart
from pcie_eq.gui.constants import SPB
from pcie_eq.impulse_csv import load_impulse_csv
from pcie_eq.impulse_source import ImpulseSourceConfig

__all__ = ["LOWPASS", "LOSSLESS", "REFLECTION", "CUSTOM", "ChannelMenu", "build_reflection_channel"]

LOWPASS = "Low-pass"
LOSSLESS = "Lossless"
REFLECTION = "Low-pass + Reflection"
CUSTOM = "Custom Impulse (CSV)"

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
    """Channel model selector with reflection settings and CSV impulse loading."""

    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, owner, alpha_row, title):
        super().__init__()
        self._alpha_row = alpha_row
        self._custom_channel = None
        self._custom_name = ""
        self._chart = None
        self._title = title

        self.combo = QComboBox()
        self.combo.addItems([LOWPASS, LOSSLESS, REFLECTION, CUSTOM])
        label = QLabel("Channel Model")
        label.setFixedWidth(120)
        combo_row = QHBoxLayout()
        combo_row.addWidget(label)
        combo_row.addWidget(self.combo, stretch=1)
        self.chart_button = QPushButton("View Channel")
        self.chart_button.setToolTip("Show the impulse response, the gain against frequency, and the pulse cursors")
        self.chart_button.clicked.connect(self._open_chart)
        combo_row.addWidget(self.chart_button)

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

        self.load_button = QPushButton("Load CSV...")
        self.load_button.setFixedWidth(120)
        self.load_button.setToolTip(
            "One column: sample weights spaced 1/32 UI apart.\n"
            "Two columns: time in UI, then the sample weight.\n"
            "The weights add up to the DC gain. The largest one becomes time zero."
        )
        self.load_button.clicked.connect(self._choose_csv)
        self.file_label = QLabel()
        self.custom_row = QWidget()
        custom = QHBoxLayout(self.custom_row)
        custom.setContentsMargins(0, 0, 0, 0)
        custom.addWidget(self.load_button)
        custom.addWidget(self.file_label, stretch=1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(combo_row)
        layout.addWidget(self.reflection_rows)
        layout.addWidget(self.custom_row)

        self._set_custom(None, "", "")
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
        """Return to the low-pass model and the default reflection settings. A loaded file is kept."""
        self.combo.setCurrentText(LOWPASS)
        self.strength_row["slider"].setValue(round(DEFAULT_STRENGTH * 1000))
        self.delay_row["slider"].setValue(round(DEFAULT_DELAY_UI * _DELAY_STEPS_PER_UI))

    def channel_config(self, alpha):
        """Return the channel for the pipeline. None means the default low-pass model."""
        if self.model == LOSSLESS:
            return ChannelConfig(mode="none")
        if self.model == REFLECTION:
            return build_reflection_channel(alpha, self.strength, round(self.delay_ui * SPB))
        if self.model == CUSTOM:
            return self._custom_channel
        return None

    def describe(self, alpha):
        if self.model == LOSSLESS:
            return LOSSLESS
        if self.model == REFLECTION:
            return f"{alpha:.3f}, {self.strength:+.3f} @ {self.delay_ui:.2f} UI"
        if self.model == CUSTOM and self._custom_channel is not None:
            return "Custom CSV"
        return f"{alpha:.3f}"

    def active_config(self, alpha):
        """Return the channel in use, with the default low-pass model spelled out."""
        return self.channel_config(alpha) or ChannelConfig(mode="legacy_lowpass", alpha=alpha)

    def update_chart(self, alpha, cursor_stages):
        """Redraw the chart window if it is open."""
        if self._chart is not None and self._chart.isVisible():
            self._chart.show_channel(self.describe(alpha), self.active_config(alpha), cursor_stages)

    def _open_chart(self):
        if self._chart is None:
            self._chart = ChannelChart(self, self._title)
        self._chart.show()
        self._chart.raise_()
        self._chart.activateWindow()
        self.changed.emit()

    def load_csv(self, path):
        """Load a custom impulse response. On failure the current one is kept and the error is raised."""
        self._set_custom(load_impulse_csv(path, SPB), os.path.basename(path), path)
        self._on_changed()

    def _set_custom(self, source, name, origin):
        """Use an impulse response as the custom channel. None removes it."""
        self._custom_name = name
        if source is None:
            self._custom_channel = None
            self.file_label.setText("No file loaded. Using Low-pass.")
            self.file_label.setToolTip("")
            return
        self._custom_channel = ChannelConfig(mode="impulse_response", impulse_source=source)
        details = f"{len(source.values) / SPB:.1f} UI, DC gain {sum(source.values):.3f}"
        shown = name if len(name) <= 24 else name[:21] + "..."
        self.file_label.setText(f"{shown} ({details})")
        self.file_label.setToolTip(f"{origin}\n{details}")

    def settings(self):
        """Return the menu's settings as JSON-ready values, including a loaded impulse response."""
        impulse = None
        if self._custom_channel is not None:
            source = self._custom_channel.impulse_source
            impulse = {
                "file_name": self._custom_name,
                "zero_index": source.impulse_zero_index,
                "values": list(source.values),
            }
        return {
            "model": self.model,
            "reflection": self.strength,
            "reflection_delay_ui": self.delay_ui,
            "custom_impulse": impulse,
        }

    def restore(self, settings):
        """Apply checked values from settings()."""
        impulse = settings["custom_impulse"]
        if impulse is None:
            self._set_custom(None, "", "")
        else:
            source = ImpulseSourceConfig(
                source_type="user_defined", length=None, amplitude=None,
                impulse_zero_index=impulse["zero_index"], values=impulse["values"],
            )
            self._set_custom(source, impulse["file_name"], f"{impulse['file_name']} (from a settings file)")
        self.strength_row["slider"].setValue(round(settings["reflection"] * 1000))
        self.delay_row["slider"].setValue(round(settings["reflection_delay_ui"] * _DELAY_STEPS_PER_UI))
        self.combo.setCurrentText(settings["model"])
        self._sync()

    def _choose_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Impulse Response", "", "CSV files (*.csv *.txt);;All files (*)")
        if not path:
            return
        try:
            self.load_csv(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Load Impulse Response", f"Could not load {os.path.basename(path)}.\n\n{error}")

    def _sync(self):
        self.strength_row["edit"].setText(f"{self.strength:.3f}")
        self.delay_row["edit"].setText(f"{self.delay_ui:.2f}")
        self.reflection_rows.setVisible(self.model == REFLECTION)
        self.custom_row.setVisible(self.model == CUSTOM)
        uses_alpha = self.model != LOSSLESS and not (self.model == CUSTOM and self._custom_channel is not None)
        for name in ("slider", "edit"):
            self._alpha_row[name].setEnabled(uses_alpha)

    def _on_changed(self):
        self._sync()
        self.changed.emit()

    def _on_edit(self, row, scale):
        try:
            row["slider"].setValue(round(float(row["edit"].text()) * scale))
        except ValueError:
            pass
        self._sync()
