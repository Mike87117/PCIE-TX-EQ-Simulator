"""
Channel menu shared by the NRZ and PAM4 tabs.

The widget owns the channel model choice, the reflection settings and the line loss. The
low-pass alpha stays with each tab's own slider and is passed in when needed.
"""

import os
from contextlib import contextmanager

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget
)

from pcie_eq.cascade import calculate_cascade, cascade_channel
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_models import (
    ALL_RATES, CASCADE, CUSTOM, DEFAULT_DELAY_UI, DEFAULT_LOSS_DB, DEFAULT_RATES, DEFAULT_STRENGTH, DELAY_STEPS_PER_UI,
    LINE_REFLECTION, LOSSLESS, LOSSY_LINE, LOSS_STEPS_PER_DB, LOWPASS, MODELS, NRZ_RATES, PAM4_RATES, REFLECTION,
    TOUCHSTONE, ChannelSettings, build_line_reflection_channel, build_reflection_channel, default_cascade,
)
from pcie_eq.channel_view import take_channel_view
from pcie_eq.gui.channel_chart import ChannelChart
from pcie_eq.control_tips import COMMON_TIPS
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.help_texts import CHANNEL_CHART_TIP
from pcie_eq.impulse_csv import load_impulse_csv
from pcie_eq.lossy_line import LOSS_LIMITS_DB
from pcie_eq.settings_format import stored_cascade, stored_impulse, stored_s21
from pcie_eq.touchstone import FULL_STOP, PORT_PAIRS, load_touchstone, s21_to_impulse

__all__ = [
    "CASCADE", "LOWPASS", "LOSSLESS", "REFLECTION", "LOSSY_LINE", "LINE_REFLECTION", "CUSTOM", "TOUCHSTONE",
    "NRZ_RATES", "PAM4_RATES", "DEFAULT_LOSS_DB", "ChannelMenu", "build_line_reflection_channel",
    "build_reflection_channel", "default_cascade",
]


class ChannelMenu(ChannelSettings, QWidget):
    """Channel model selector with reflection and line loss settings, and loading of CSV and S-parameter files."""

    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, owner, alpha_row, title, rates):
        super().__init__()
        self._alpha_row = alpha_row
        self._custom_channel = None
        self._custom_name = self._custom_origin = ""
        self._rates = rates
        self._s21 = None
        self._s21_name = self._s21_origin = ""
        self._s21_channel = None
        self._cascade = default_cascade(rates)
        self._used_model = LOWPASS
        self._line_rate = None
        self._chart = None
        self._title = title

        self.combo = QComboBox()
        self.combo.addItems(MODELS)
        set_tip(self.combo, COMMON_TIPS["model"])
        label = QLabel("Channel Model")
        label.setFixedWidth(120)
        combo_row = QHBoxLayout()
        combo_row.addWidget(link_label(label, self.combo))
        combo_row.addWidget(self.combo, stretch=1)
        self.rate_combo = QComboBox()
        self.rate_combo.addItems(self._rates)
        self.rate_combo.setCurrentText(next(rate for rate in DEFAULT_RATES if rate in self._rates))
        set_tip(self.rate_combo, COMMON_TIPS["rate"])
        self.rate_combo.currentIndexChanged.connect(self._on_s21_option_changed)
        combo_row.addWidget(self.rate_combo)
        self.chart_button = QPushButton("View Channel")
        set_tip(self.chart_button, CHANNEL_CHART_TIP)
        self.chart_button.clicked.connect(self._open_chart)
        combo_row.addWidget(self.chart_button)

        self.strength_row = owner.make_slider("Reflection", -500, 500, round(DEFAULT_STRENGTH * 1000))
        self.strength_row["edit"].set_range(-0.5, 0.5, 3)
        set_tip(self.strength_row["slider"], COMMON_TIPS["reflection"])
        self.delay_row = owner.make_slider(
            "Refl. Delay (UI)", DELAY_STEPS_PER_UI, 16 * DELAY_STEPS_PER_UI, round(DEFAULT_DELAY_UI * DELAY_STEPS_PER_UI)
        )
        set_tip(self.delay_row["slider"], COMMON_TIPS["delay"])
        self.delay_row["edit"].set_range(1.0, 16.0, 2)

        self.reflection_rows = QWidget()
        rows = QVBoxLayout(self.reflection_rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        rows.addLayout(self.strength_row["layout"])
        rows.addLayout(self.delay_row["layout"])

        self.loss_row = owner.make_slider(
            "Loss (dB)", *(round(limit * LOSS_STEPS_PER_DB) for limit in (*LOSS_LIMITS_DB, DEFAULT_LOSS_DB))
        )
        self.loss_row["edit"].set_range(*LOSS_LIMITS_DB, 1)
        set_tip(self.loss_row["slider"], COMMON_TIPS["loss"])
        self.keep_box = QCheckBox("Keep Line")
        self.keep_box.setFixedWidth(120)
        set_tip(self.keep_box, COMMON_TIPS["keep_line"])
        self.keep_box.toggled.connect(self._on_keep_line)
        self.keep_label = QLabel()
        keep_row = QHBoxLayout()
        keep_row.addWidget(self.keep_box)
        keep_row.addWidget(self.keep_label, stretch=1)
        self.line_row = QWidget()
        rows = QVBoxLayout(self.line_row)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        rows.addLayout(self.loss_row["layout"])
        rows.addLayout(keep_row)

        self.load_button = QPushButton("Load CSV...")
        self.load_button.setFixedWidth(120)
        set_tip(self.load_button, COMMON_TIPS["csv"])
        self.load_button.clicked.connect(self._choose_csv)
        self.file_label = QLabel()
        self.custom_row = QWidget()
        custom = QVBoxLayout(self.custom_row)
        custom.setContentsMargins(0, 0, 0, 0)
        custom.setSpacing(4)
        custom.addWidget(self.load_button)
        custom.addWidget(self.file_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(combo_row)
        layout.addWidget(self.line_row)
        layout.addWidget(self.reflection_rows)
        layout.addWidget(self.custom_row)
        layout.addWidget(self._build_s21_row())
        self.parts_button = QPushButton("Edit Parts...")
        self.parts_button.setFixedWidth(120)
        set_tip(self.parts_button, COMMON_TIPS["parts"])
        self.parts_label = QLabel()
        self.parts_row = QWidget()
        rows = QVBoxLayout(self.parts_row)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        rows.addWidget(self.parts_button)
        rows.addWidget(self.parts_label)
        layout.addWidget(self.parts_row)

        self._set_custom(None, "", "")
        self._set_s21(None, "", "")
        self._sync()
        self.combo.currentIndexChanged.connect(self._on_model_changed)
        for row, scale in self._slider_rows():
            row["slider"].valueChanged.connect(self._on_changed)
            row["slider"].sliderReleased.connect(self.released)
            row["edit"].committed.connect(lambda row=row, scale=scale: self._on_edit(row, scale))

    def _slider_rows(self):
        """Every slider row with its steps per unit."""
        return (
            (self.strength_row, 1000), (self.delay_row, DELAY_STEPS_PER_UI), (self.loss_row, LOSS_STEPS_PER_DB),
        )

    def _build_s21_row(self):
        self.s21_button = QPushButton("Load S-params...")
        self.s21_button.setFixedWidth(120)
        set_tip(self.s21_button, COMMON_TIPS["s21"])
        self.s21_button.clicked.connect(self._choose_sparameters)
        self.s21_label = QLabel()

        self.pairs_combo = QComboBox()
        self.pairs_combo.addItems(PORT_PAIRS)
        set_tip(self.pairs_combo, COMMON_TIPS["port_pairs"])
        self.pairs_combo.currentIndexChanged.connect(self._on_s21_option_changed)
        pairs_label = QLabel("Port Pairs")
        pairs_label.setFixedWidth(120)
        self.pairs_row = QWidget()
        pairs = QHBoxLayout(self.pairs_row)
        pairs.setContentsMargins(0, 0, 0, 0)
        pairs.addWidget(link_label(pairs_label, self.pairs_combo))
        pairs.addWidget(self.pairs_combo, stretch=1)

        self.s21_row = QWidget()
        rows = QVBoxLayout(self.s21_row)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        rows.addWidget(self.s21_button)
        rows.addWidget(self.s21_label)
        rows.addWidget(self.pairs_row)
        return self.s21_row

    @property
    def rate(self):
        return self.rate_combo.currentText()

    @property
    def symbol_rate(self):
        """Symbols per second at the selected data rate."""
        return self._rates[self.rate]

    @property
    def cascade(self):
        """The Cascade of the model Cascaded Parts. It is kept while another model is in use."""
        return self._cascade

    def set_cascade(self, cascade):
        """Use other parts. If they do not work at this data rate, keep the present ones and raise ValueError."""
        if cascade == self._cascade:
            return
        cascade_channel(cascade, self.symbol_rate, SPB)
        self._cascade = cascade
        self._on_changed()

    @property
    def model(self):
        return self.combo.currentText()

    @property
    def strength(self):
        return self.strength_row["slider"].value() / 1000

    @property
    def delay_ui(self):
        return self.delay_row["slider"].value() / DELAY_STEPS_PER_UI

    @property
    def loss_db(self):
        return self.loss_row["slider"].value() / LOSS_STEPS_PER_DB

    def use_line(self, other, rate):
        """
        Use the line of a channel menu, which can be this one, at a data rate of this menu.

        Return a message if a loaded file had to be unloaded, or "". The caller shows it when all settings are in place.
        """
        line_rate = other.line_rate
        is_kept = other.keep_box.isChecked() or ALL_RATES[line_rate] != self._rates[rate]
        message = ""
        with self._silent():
            for (row, _), (source, _) in zip(self._slider_rows(), other._slider_rows()):
                row["slider"].setValue(source["slider"].value())
            self.combo.setCurrentText(other.model)
            self.rate_combo.setCurrentText(rate)
        self._set_line_rate(line_rate if is_kept else None)
        if rate != self._used_rate:
            try:
                self._set_s21(self._s21, self._s21_name, self._s21_origin)
            except ValueError as error:
                message = self._unload_s21(error)
        self._sync()
        return message

    @contextmanager
    def _silent(self):
        """Change several settings without a signal for each of them. The caller calls _sync() at the end."""
        widgets = (self.combo, self.rate_combo, *(row["slider"] for row, _ in self._slider_rows()))
        blocked = [(widget, widget.blockSignals(True)) for widget in widgets]
        try:
            yield
        finally:
            for widget, was_blocked in blocked:
                widget.blockSignals(was_blocked)

    def _set_line_rate(self, rate):
        """Keep the line of this data rate, or None to use the settings at every rate."""
        self._line_rate = rate
        self.keep_box.blockSignals(True)
        self.keep_box.setChecked(rate is not None)
        self.keep_box.blockSignals(False)

    def _on_keep_line(self, is_kept):
        self._set_line_rate(self.rate if is_kept else None)
        self._on_changed()

    def is_slider_down(self):
        return any(row["slider"].isSliderDown() for row, _ in self._slider_rows())

    def reset(self):
        """Return to the low-pass model and the default reflection and loss settings. A loaded file is kept."""
        with self._silent():
            self.combo.setCurrentText(LOWPASS)
            self.strength_row["slider"].setValue(round(DEFAULT_STRENGTH * 1000))
            self.delay_row["slider"].setValue(round(DEFAULT_DELAY_UI * DELAY_STEPS_PER_UI))
            self.loss_row["slider"].setValue(round(DEFAULT_LOSS_DB * LOSS_STEPS_PER_DB))
        self._set_line_rate(None)
        self._sync()

    def update_chart(self, alpha, config, phase):
        """Redraw the chart window if it is open. config is the simulation config, and phase the sampling phase in samples."""
        if self._chart is not None and self._chart.isVisible():
            self._chart.show_channel(self.describe(alpha), take_channel_view(self.active_config(alpha), config, phase))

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
        self._custom_name, self._custom_origin = name, origin
        if source is None:
            self._custom_channel = None
            self.file_label.setText("No file loaded. Using Low-pass.")
            set_tip(self.file_label, "")
            return
        self._custom_channel = ChannelConfig(mode="impulse_response", impulse_source=source)
        details = f"{len(source.values) / SPB:.1f} UI, DC gain {sum(source.values):.3f}"
        self._custom_details = details
        shown = name if len(name) <= 24 else name[:21] + "..."
        self.file_label.setText(f"{shown} ({details})")
        set_tip(self.file_label, f"{origin}\n{details}")

    def load_sparameters(self, path):
        """Load an S-parameter file. On failure the current one is kept and the error is raised."""
        self._set_s21(load_touchstone(path), os.path.basename(path), path)
        self._on_changed()

    def _set_s21(self, data, name, origin):
        """Use S-parameters at the selected data rate, or raise ValueError. None removes them."""
        if data is None:
            self._s21 = self._s21_channel = None
            self._s21_name = self._s21_origin = ""
            self._used_rate = self.rate
            self.pairs_row.hide()
            self.s21_label.setText("No file loaded. Using Low-pass.")
            set_tip(self.s21_label, "")
            return
        symbol_rate = self.symbol_rate
        channel = ChannelConfig(mode="impulse_response", impulse_source=s21_to_impulse(data, symbol_rate, SPB))
        self._s21, self._s21_name, self._s21_origin, self._s21_channel = data, name, origin, channel
        self._used_rate = self.rate
        self.pairs_row.setVisible(data.port_pairs is not None)
        if data.port_pairs is not None:
            self._select_silently(self.pairs_combo, data.port_pairs)

        nyquist, first, last = symbol_rate / 2, data.frequency_hz[0], data.frequency_hz[-1]
        details = f"{data.loss_db(nyquist):.1f} dB at {nyquist / 1e9:g} GHz"
        kind = f"SDD21, {data.port_pairs}" if data.port_pairs else "S21"
        tip = f"{origin}\n{kind}\nLoss {details}\n{data.frequency_hz.size} points, {first / 1e9:.4g} to {last / 1e9:.4g} GHz"
        if last < FULL_STOP * symbol_rate:
            details += ", limited data"
            tip += (
                f"\nThe file ends below {FULL_STOP * symbol_rate / 1e9:g} GHz, "
                "so the eye looks smaller here than with complete data."
            )
        self._s21_details = details
        shown = name if len(name) <= 24 else name[:21] + "..."
        self.s21_label.setText(f"{shown} ({details})")
        set_tip(self.s21_label, tip)

    def _on_model_changed(self):
        """Use the chosen model. Parts that were kept from another data rate may not work at this one."""
        if self.model == CASCADE:
            try:
                cascade_channel(self._cascade, self.symbol_rate, SPB)
            except ValueError as error:
                self._select_silently(self.combo, self._used_model)
                QMessageBox.warning(self, CASCADE, f"The parts cannot be used at {self.rate}.\n\n{error}")
                return
        self._on_changed()

    def _on_s21_option_changed(self):
        """Use the loaded file with the selected data rate and port pairs, or go back to the previous ones."""
        if self.model == CASCADE:
            try:
                cascade_channel(self._cascade, self.symbol_rate, SPB)
            except ValueError as error:
                wanted = self.rate
                self._select_silently(self.rate_combo, self._used_rate)
                QMessageBox.warning(self, CASCADE, f"The parts cannot be used at {wanted}.\n\n{error}")
                return
        data = self._s21
        try:
            if data is not None and data.port_pairs is not None:
                data = data.with_port_pairs(self.pairs_combo.currentText())
            self._set_s21(data, self._s21_name, self._s21_origin)
        except ValueError as error:
            if self.model != TOUCHSTONE:
                # A file that is not in use must not block the data rate, which also sets the reference CTLE.
                message = self._unload_s21(error)
                self._on_changed()
                QMessageBox.warning(self, "S-parameters", message)
                return
            wanted = self.rate
            if self._s21.port_pairs is not None:
                wanted += f" with the port pairs {self.pairs_combo.currentText()}"
                self._select_silently(self.pairs_combo, self._s21.port_pairs)
            self._select_silently(self.rate_combo, self._used_rate)
            QMessageBox.warning(self, "S-parameters", f"{self._s21_name} cannot be used at {wanted}.\n\n{error}")
            return
        self._on_changed()

    def _unload_s21(self, error):
        """Remove a file that is not in use and does not fit the data rate. Return the message about it."""
        name = self._s21_name
        self._set_s21(None, "", "")
        return (
            f"{name} cannot be used at {self.rate}. It is not in use now, so it was unloaded.\n"
            f"Edit > Undo brings it back.\n\n{error}"
        )

    @staticmethod
    def _select_silently(combo, text):
        combo.blockSignals(True)
        try:
            combo.setCurrentText(text)
        finally:
            combo.blockSignals(False)

    def state(self):
        """Return everything that restore_state() needs. The loaded files are not copied."""
        source = self._custom_channel.impulse_source if self._custom_channel is not None else None
        return (
            self.model, tuple(row["slider"].value() for row, _ in self._slider_rows()), self.rate, self._line_rate,
            (source, self._custom_name, self._custom_origin), (self._s21, self._s21_name, self._s21_origin),
            self._cascade,
        )

    def restore_state(self, state):
        model, values, rate, line_rate, custom, s21, self._cascade = state
        self._set_custom(*custom)
        self._select_silently(self.rate_combo, rate)
        self._set_line_rate(line_rate)
        self._set_s21(*s21)
        with self._silent():
            for (row, _), value in zip(self._slider_rows(), values):
                row["slider"].setValue(value)
            self.combo.setCurrentText(model)
        self._sync()

    def restore(self, settings):
        """Apply checked values from channel_settings()."""
        self._cascade = stored_cascade(settings["cascade"])
        impulse = settings["custom_impulse"]
        if impulse is None:
            self._set_custom(None, "", "")
        else:
            self._set_custom(stored_impulse(impulse), impulse["file_name"], f"{impulse['file_name']} (from a settings file)")
        self._select_silently(self.rate_combo, settings["data_rate"])
        self._set_line_rate(settings["line_rate"])
        stored = settings["s_parameters"]
        if stored is None:
            self._set_s21(None, "", "")
        else:
            self._set_s21(stored_s21(stored), stored["file_name"], f"{stored['file_name']} (from a settings file)")
        with self._silent():
            self.strength_row["slider"].setValue(round(settings["reflection"] * 1000))
            self.delay_row["slider"].setValue(round(settings["reflection_delay_ui"] * DELAY_STEPS_PER_UI))
            self.loss_row["slider"].setValue(round(settings["line_loss_db"] * LOSS_STEPS_PER_DB))
            self.combo.setCurrentText(settings["model"])
        self._sync()

    def _choose_csv(self):
        self._choose_file("Load Impulse Response", "CSV files (*.csv *.txt);;All files (*)", self.load_csv)

    def _choose_sparameters(self):
        self._choose_file("Load S-parameters", "Touchstone files (*.s2p *.s4p *.ts);;All files (*)", self.load_sparameters)

    def _choose_file(self, title, file_filter, load):
        path, _ = QFileDialog.getOpenFileName(self, title, "", file_filter)
        if not path:
            return
        try:
            load(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, title, f"Could not load {os.path.basename(path)}.\n\n{error}")

    def _sync(self):
        self._used_model = self.model
        self.strength_row["edit"].show_value(f"{self.strength:.3f}")
        self.delay_row["edit"].show_value(f"{self.delay_ui:.2f}")
        self.loss_row["edit"].show_value(f"{self.loss_db:.1f}")
        text = tip = ""
        if self._line_rate is not None:
            loss, delay = self.line_now()
            limit, tip = self.reflection_limit()
            now = f"{loss:.1f} dB" + (f", {delay:.2f} UI" if self.model == LINE_REFLECTION else "")
            text = f"Set at {self._line_rate}. At {self.rate}: {now}" + (f" ({limit})" if limit else "")
        self.keep_label.setText(text)
        set_tip(self.keep_label, tip)
        self.reflection_rows.setVisible(self.model in (REFLECTION, LINE_REFLECTION))
        self.line_row.setVisible(self.line_loss_db is not None)
        self.custom_row.setVisible(self.model == CUSTOM)
        self.s21_row.setVisible(self.model == TOUCHSTONE)
        self.parts_row.setVisible(self.model == CASCADE)
        if self.model == CASCADE:
            count = len(self._cascade.parts)
            text = f"{count} part{'s' if count > 1 else ''}, {self._cascade_loss():.1f} dB at {self.symbol_rate / 2e9:g} GHz"
            is_limited = calculate_cascade(self._cascade).frequency_hz[-1] < FULL_STOP * self.symbol_rate
            self.parts_label.setText(text + (", limited data" if is_limited else ""))
            set_tip(self.parts_label, (
                f"The file of a part ends below {FULL_STOP * self.symbol_rate / 1e9:g} GHz, "
                "so the eye looks smaller here than with complete data."
            ) if is_limited else "")
        # A file model without a file still uses the low-pass channel.
        has_file = (self.model == CUSTOM and self._custom_channel is not None) or (
            self.model == TOUCHSTONE and self._s21_channel is not None
        )
        uses_alpha = self.model not in (LOSSLESS, LOSSY_LINE, LINE_REFLECTION, CASCADE) and not has_file
        for name in ("slider", "edit"):
            self._alpha_row[name].setEnabled(uses_alpha)
        if "widget" in self._alpha_row:
            self._alpha_row["widget"].setVisible(uses_alpha)

    def _on_changed(self):
        self._sync()
        self.changed.emit()

    def _on_edit(self, row, scale):
        try:
            row["slider"].setValue(round(float(row["edit"].text()) * scale))
        except ValueError:
            pass
        self._sync()
