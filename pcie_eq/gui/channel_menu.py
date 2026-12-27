"""
Channel menu shared by the NRZ and PAM4 tabs.

The widget owns the channel model choice, the reflection settings and the line loss. The
low-pass alpha stays with each tab's own slider and is passed in when needed.
"""

import math
import os
from contextlib import contextmanager

import numpy as np
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget
)

from pcie_eq.cascade import EXAMPLES, Cascade, Part, calculate_cascade, cascade_channel, part_ends
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.gui.channel_chart import ChannelChart
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.impulse_csv import MAX_SAMPLES, load_impulse_csv
from pcie_eq.impulse_source import ImpulseSourceConfig
from pcie_eq.lossy_line import LOSS_LIMITS_DB, build_lossy_line, loss_at_ratio
from pcie_eq.touchstone import FULL_STOP, PORT_PAIRS, check_s21, load_touchstone, s21_to_impulse

__all__ = [
    "CASCADE", "LOWPASS", "LOSSLESS", "REFLECTION", "LOSSY_LINE", "LINE_REFLECTION", "CUSTOM", "TOUCHSTONE",
    "NRZ_RATES", "PAM4_RATES", "DEFAULT_LOSS_DB", "ChannelMenu", "build_line_reflection_channel",
    "build_reflection_channel", "cascade_settings", "default_cascade", "stored_cascade", "stored_s21",
]

LOWPASS = "Low-pass"
LOSSLESS = "Lossless"
REFLECTION = "Low-pass + Reflection"
LOSSY_LINE = "Lossy Line"
LINE_REFLECTION = "Lossy Line + Reflection"
CUSTOM = "Custom Impulse (CSV)"
TOUCHSTONE = "S-parameters (.s2p, .s4p)"
CASCADE = "Cascaded Parts"

# Data rates and their symbols per second. PAM4 sends two bits with each symbol.
NRZ_RATES = {"2.5 GT/s": 2.5e9, "5 GT/s": 5e9, "8 GT/s": 8e9, "16 GT/s": 16e9, "32 GT/s": 32e9}
PAM4_RATES = {"64 GT/s": 32e9, "128 GT/s": 64e9}
# The names differ, so a line of one tab can be kept in the other tab.
_ALL_RATES = {**NRZ_RATES, **PAM4_RATES}
DEFAULT_RATES = ("16 GT/s", "64 GT/s")

DEFAULT_STRENGTH = 0.2
DEFAULT_DELAY_UI = 3.0
_DELAY_STEPS_PER_UI = 4
DEFAULT_LOSS_DB = 15.0
_LOSS_STEPS_PER_DB = 2
# The low-pass response is cut where the remaining tail sums to less than this.
_TAIL = 1e-6
# np.convolve becomes about 50 times slower beyond roughly 10000 points, which freezes the
# sliders. This limit only matters for alpha below 0.0017; at 0.001 the lost tail is 0.03%.
_MAX_LOWPASS_LENGTH = 8192
_MAX_UI = MAX_SAMPLES // SPB
# A late reflection is only marked as cut if more than this part of it is missing.
_MAX_CUT = 0.05


def _with_reflection(values, strength, delay_samples, zero_index=0):
    """Return the channel with these impulse response values, plus a copy that is weaker and arrives later."""
    direct = np.concatenate([values, np.zeros(delay_samples)])
    echo = np.concatenate([np.zeros(delay_samples), values])
    source = ImpulseSourceConfig(
        source_type="user_defined", length=None, amplitude=None, impulse_zero_index=zero_index,
        values=tuple((direct + strength * echo)[:MAX_SAMPLES].tolist()),
    )
    return ChannelConfig(mode="impulse_response", impulse_source=source)


def build_reflection_channel(alpha, strength, delay_samples):
    """Low-pass response h[k] = alpha * (1 - alpha)^k plus strength * h[k - delay_samples]."""
    length = min(math.ceil(math.log(_TAIL) / math.log1p(-alpha)), _MAX_LOWPASS_LENGTH)
    return _with_reflection([alpha * (1.0 - alpha) ** k for k in range(length)], strength, delay_samples)


def build_line_reflection_channel(loss_db, strength, delay_samples, rate_ratio=1.0):
    """Lossy line response h[k] plus strength * h[k - delay_samples]."""
    line = build_lossy_line(loss_db, SPB, rate_ratio).impulse_source
    return _with_reflection(line.values, strength, delay_samples, line.impulse_zero_index)


def stored_s21(stored):
    """Return the S21Data of checked "s_parameters" settings, or raise ValueError."""
    def values(curve):
        return np.array(curve["real"]) + 1j * np.array(curve["imag"])

    return check_s21(
        stored["frequency_hz"], *map(values, stored["curves"]), port_pairs=stored["port_pairs"],
        reflections=tuple(tuple(map(values, ends)) for ends in stored["reflections"] or ()),
        reference_ohm=stored["reference_ohm"],
    )


def _stored_curve(curve):
    return {"real": curve.real.tolist(), "imag": curve.imag.tolist()}


def _stored_file(data, name):
    return {
        "file_name": name,
        "frequency_hz": data.frequency_hz.tolist(),
        "port_pairs": data.port_pairs,
        "curves": [_stored_curve(curve) for curve in data.curves],
        # Older settings files have no reflections.
        "reflections": [[_stored_curve(curve) for curve in ends] for ends in data.reflections] or None,
        "reference_ohm": data.reference_ohm,
    }


def default_cascade(rates):
    """The parts that a new window starts with. The PAM4 rates have no published budget for each part."""
    return EXAMPLES["PCIe 4.0 Budget, 28 dB" if rates is NRZ_RATES else "PCIe 5.0 Budget, 36 dB"]


# The settings of a part that are stored as they are.
_PART_VALUES = ("name", "loss_db", "impedance_ohm", "delay_ps", "c_in_ff", "c_out_ff")


def cascade_settings(cascade):
    """Return the parts as JSON-ready values, including the loaded files' data."""
    return {
        "loss_frequency_ghz": cascade.loss_frequency_ghz,
        "termination_ohm": cascade.termination_ohm,
        "parts": [
            {
                **{name: getattr(part, name) for name in _PART_VALUES},
                "s_parameters": None if part.data is None else _stored_file(part.data, part.file_name),
            } for part in cascade.parts
        ],
    }


def stored_cascade(stored):
    """Return the Cascade of checked settings, or raise ValueError."""
    parts = []
    for part in stored["parts"]:
        file = part["s_parameters"]
        parts.append(Part(
            **{name: part[name] for name in _PART_VALUES}, file_name=file["file_name"] if file else "",
            data=stored_s21(file) if file else None,
        ))
    return Cascade(tuple(parts), stored["loss_frequency_ghz"], stored["termination_ohm"])


class ChannelMenu(QWidget):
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
        self.combo.addItems([LOWPASS, LOSSLESS, REFLECTION, LOSSY_LINE, LINE_REFLECTION, CUSTOM, TOUCHSTONE, CASCADE])
        set_tip(
            self.combo,
            "What the signal goes through between the transmitter and the receiver.\n"
            "Low-pass: a simple filter, set by Low-pass Alpha.\n"
            "Lossless: the signal arrives unchanged.\n"
            "Lossy Line: a line with conductor and dielectric loss, set by its loss in dB.\n"
            "+ Reflection: adds one echo of the signal.\n"
            "Custom Impulse: an impulse response from a CSV file.\n"
            "S-parameters: a measured or simulated channel from a Touchstone file.\n"
            "Cascaded Parts: packages, boards and connectors behind each other."
        )
        label = QLabel("Channel Model")
        label.setFixedWidth(120)
        combo_row = QHBoxLayout()
        combo_row.addWidget(link_label(label, self.combo))
        combo_row.addWidget(self.combo, stretch=1)
        self.rate_combo = QComboBox()
        self.rate_combo.addItems(self._rates)
        self.rate_combo.setCurrentText(next(rate for rate in DEFAULT_RATES if rate in self._rates))
        set_tip(
            self.rate_combo,
            "Data rate. It sets how much loss of an S-parameter file the signal sees,\n"
            "and which PCIe reference CTLE is used. The other channel models and the simplified CTLE\n"
            "are defined per UI, so the data rate does not change them. A lossy line does if Keep Line is on,\n"
            "and Cascaded Parts always do."
        )
        self.rate_combo.currentIndexChanged.connect(self._on_s21_option_changed)
        combo_row.addWidget(self.rate_combo)
        self.chart_button = QPushButton("View Channel")
        set_tip(self.chart_button, "Show the impulse response, the gain against frequency, and the pulse cursors")
        self.chart_button.clicked.connect(self._open_chart)
        combo_row.addWidget(self.chart_button)

        self.strength_row = owner.make_slider("Reflection", -500, 500, round(DEFAULT_STRENGTH * 1000))
        self.strength_row["edit"].set_range(-0.5, 0.5, 3)
        set_tip(self.strength_row["slider"], "Echo size relative to the main signal. Negative values invert the echo.")
        self.delay_row = owner.make_slider(
            "Refl. Delay (UI)", _DELAY_STEPS_PER_UI, 16 * _DELAY_STEPS_PER_UI, round(DEFAULT_DELAY_UI * _DELAY_STEPS_PER_UI)
        )
        set_tip(self.delay_row["slider"], "How much later than the signal the echo arrives, in UI.")
        self.delay_row["edit"].set_range(1.0, 16.0, 2)

        self.reflection_rows = QWidget()
        rows = QVBoxLayout(self.reflection_rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        rows.addLayout(self.strength_row["layout"])
        rows.addLayout(self.delay_row["layout"])

        self.loss_row = owner.make_slider(
            "Loss (dB)", *(round(limit * _LOSS_STEPS_PER_DB) for limit in (*LOSS_LIMITS_DB, DEFAULT_LOSS_DB))
        )
        self.loss_row["edit"].set_range(*LOSS_LIMITS_DB, 1)
        set_tip(
            self.loss_row["slider"],
            "Loss of the line at the Nyquist frequency, which is half of the symbol rate.\n"
            "With Keep Line, this is the loss at the data rate at which it was switched on.\n"
            "Half of it comes from the conductor, and half from the dielectric."
        )
        self.keep_box = QCheckBox("Keep Line")
        self.keep_box.setFixedWidth(120)
        set_tip(
            self.keep_box,
            "On: the same line is used at every data rate, so a higher rate has more loss.\n"
            "A reflection keeps its time, so it is more UI later at a higher rate.\n"
            "Off: the loss and the delay belong to the selected data rate."
        )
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
        set_tip(
            self.load_button,
            "One column: sample weights spaced 1/32 UI apart.\n"
            "Two columns: time in UI, then the sample weight.\n"
            "The weights add up to the DC gain. The largest one becomes time zero."
        )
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
        set_tip(self.parts_button, "Choose the parts of the channel, such as packages, boards, connectors and S-parameter files.")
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
            (self.strength_row, 1000), (self.delay_row, _DELAY_STEPS_PER_UI), (self.loss_row, _LOSS_STEPS_PER_DB),
        )

    def _build_s21_row(self):
        self.s21_button = QPushButton("Load S-params...")
        self.s21_button.setFixedWidth(120)
        set_tip(
            self.s21_button,
            "Touchstone file. A .s2p file is used from port 1 to port 2 (S21).\n"
            "A .s4p file is used as a differential pair (SDD21).\n"
            "The source and the load are matched to the file's reference resistance."
        )
        self.s21_button.clicked.connect(self._choose_sparameters)
        self.s21_label = QLabel()

        self.pairs_combo = QComboBox()
        self.pairs_combo.addItems(PORT_PAIRS)
        set_tip(
            self.pairs_combo,
            "Which input port leads to which output port, first the positive line and then the negative line.\n"
            "It is found from the losses when a file is loaded. Change it if your file is numbered differently."
        )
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
    def s_parameters(self):
        """Return (S21Data, name) if the channel in use is an S-parameter file or has several parts, or None."""
        if self.model == CASCADE:
            return calculate_cascade(self._cascade), CASCADE
        return (self._s21, self._s21_name) if self.model == TOUCHSTONE and self._s21 is not None else None

    @property
    def cascade(self):
        """The Cascade of the model Cascaded Parts. It is kept while another model is in use."""
        return self._cascade

    @property
    def part_ends(self):
        """Return (name, end as a fraction of the channel's delay) of each part in use."""
        if self.model != CASCADE:
            return []
        return [(part.name, end) for part, end in zip(self._cascade.parts, part_ends(self._cascade))]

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
        return self.delay_row["slider"].value() / _DELAY_STEPS_PER_UI

    @property
    def loss_db(self):
        return self.loss_row["slider"].value() / _LOSS_STEPS_PER_DB

    @property
    def line_loss_db(self):
        """Loss setting of the lossy line, or None for any other channel model."""
        return self.loss_db if self.model in (LOSSY_LINE, LINE_REFLECTION) else None

    @property
    def line_rate(self):
        """The data rate that the loss setting belongs to. For a kept line, it can be one of the other tab."""
        return self._line_rate or self.rate

    @property
    def _rate_ratio(self):
        return self.symbol_rate / _ALL_RATES[self.line_rate]

    def _line_now(self):
        """Return the loss and the reflection delay at the selected data rate."""
        return loss_at_ratio(self.loss_db, self._rate_ratio), self.delay_ui * self._rate_ratio

    def _reflection_limit(self, ratio=None):
        """
        Tell what is missing of the reflection of a line at ratio times its symbol rate, or at the selected rate.

        A kept line can have a very late reflection at a higher rate, but the channel has at most MAX_SAMPLES.
        Return a word and an explanation, or two empty texts.
        """
        ratio = self._rate_ratio if ratio is None else ratio
        if self.model != LINE_REFLECTION or self.strength == 0.0:
            return "", ""
        delay = self.delay_ui * ratio
        size = np.abs(build_lossy_line(self.loss_db, SPB, ratio).impulse_source.values)
        missing = size[max(0, MAX_SAMPLES - round(delay * SPB)):].sum() / size.sum()
        if missing > 1.0 - _MAX_CUT:
            return "left out", (
                f"The reflection comes {delay:.2f} UI late. The simulation has only {_MAX_UI} UI, so it is left out."
            )
        if missing > _MAX_CUT:
            return "cut", (
                f"The reflection comes {delay:.2f} UI late. The simulation has only {_MAX_UI} UI, so its end is cut off."
            )
        return "", ""

    def explain_reflection_limit(self, symbol_rate):
        """Return what is missing of the reflection at any symbol rate per second, or "" for nothing."""
        return self._reflection_limit(symbol_rate / _ALL_RATES[self.line_rate])[1]

    def describe_line(self):
        """Return the settings of the line, at the data rate that they belong to."""
        text = f"{self.loss_db:.1f} dB at {self.line_rate}"
        if self.model == LINE_REFLECTION:
            text += f", reflection {self.strength:+.3f} after {self.delay_ui:.2f} UI"
        return text

    def line_at(self, symbol_rate):
        """Return the loss and the channel of the line at any symbol rate per second."""
        ratio = symbol_rate / _ALL_RATES[self.line_rate]
        return loss_at_ratio(self.loss_db, ratio), self.line_channel(self.loss_db, ratio)

    def line_channel(self, loss_db, ratio=None):
        """
        Return the channel with another loss setting, and with the reflection if the model has one.

        It is used at ratio times the symbol rate of the setting, or at the selected data rate for None.
        """
        ratio = self._rate_ratio if ratio is None else ratio
        if self.model == LINE_REFLECTION:
            delay = max(1, round(self.delay_ui * ratio * SPB))
            return build_line_reflection_channel(loss_db, self.strength, delay, ratio)
        return build_lossy_line(loss_db, SPB, ratio)

    def use_line(self, other, rate):
        """
        Use the line of a channel menu, which can be this one, at a data rate of this menu.

        Return a message if a loaded file had to be unloaded, or "". The caller shows it when all settings are in place.
        """
        line_rate = other.line_rate
        is_kept = other.keep_box.isChecked() or _ALL_RATES[line_rate] != self._rates[rate]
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
            self.delay_row["slider"].setValue(round(DEFAULT_DELAY_UI * _DELAY_STEPS_PER_UI))
            self.loss_row["slider"].setValue(round(DEFAULT_LOSS_DB * _LOSS_STEPS_PER_DB))
        self._set_line_rate(None)
        self._sync()

    def channel_config(self, alpha):
        """Return the channel for the pipeline. None means the default low-pass model."""
        if self.model == LOSSLESS:
            return ChannelConfig(mode="none")
        if self.model == REFLECTION:
            return build_reflection_channel(alpha, self.strength, round(self.delay_ui * SPB))
        if self.model in (LOSSY_LINE, LINE_REFLECTION):
            return self.line_channel(self.loss_db)
        if self.model == CUSTOM:
            return self._custom_channel
        if self.model == TOUCHSTONE:
            return self._s21_channel
        if self.model == CASCADE:
            return cascade_channel(self._cascade, self.symbol_rate, SPB)
        return None

    def describe(self, alpha):
        if self.model == LOSSLESS:
            return LOSSLESS
        if self.model == REFLECTION:
            return f"{alpha:.3f}, {self.strength:+.3f} @ {self.delay_ui:.2f} UI"
        if self.model == LINE_REFLECTION:
            loss, delay = self._line_now()
            limit = self._reflection_limit()[0]
            return f"{loss:.1f} dB, {self.strength:+.3f} @ {delay:.2f} UI" + (f" ({limit})" if limit else "")
        if self.model == LOSSY_LINE:
            return f"Line, {self._line_now()[0]:.1f} dB"
        if self.model == CUSTOM and self._custom_channel is not None:
            return "Custom CSV"
        if self.model == TOUCHSTONE and self._s21_channel is not None:
            return f"{'S4P' if self._s21.port_pairs else 'S2P'}, {self.rate}"
        if self.model == CASCADE:
            return f"Parts, {self._cascade_loss():.1f} dB"
        return f"{alpha:.3f}"

    def _cascade_loss(self):
        return calculate_cascade(self._cascade).loss_db(self.symbol_rate / 2)

    def _describe_parts(self):
        cascade, texts = self._cascade, []
        for part in cascade.parts:
            pads = [f"{size:g} fF at its {end}" for size, end in ((part.c_in_ff, "input"), (part.c_out_ff, "output")) if size]
            values = [part.file_name] if part.data is not None else [
                f"{part.loss_db:g} dB", f"{part.impedance_ohm:g} Ω", f"{part.delay_ps:g} ps",
            ]
            texts.append(f"{part.name} ({', '.join([*values, *pads])})")
        return (
            f"{self._cascade_loss():.1f} dB at {self.symbol_rate / 2e9:g} GHz, termination {cascade.termination_ohm:g} Ω, "
            f"part losses at {cascade.loss_frequency_ghz:g} GHz: {'; '.join(texts)}"
        )

    def full_description(self, alpha):
        """Everything that decides the channel, for a report. A file is given by its name, without its folder."""
        lowpass, (loss, delay) = f"alpha {alpha:.3f}", self._line_now()
        line = f"{loss:.1f} dB at the Nyquist frequency"
        if self._line_rate is not None:
            line += f" of {self.rate} (set to {self.loss_db:.1f} dB at {self._line_rate})"
        if self.model != LINE_REFLECTION:
            delay = self.delay_ui
        reflection = f"strength {self.strength:+.3f}, delay {delay:.3f} UI"
        if self.model == LOSSLESS:
            return LOSSLESS
        if self.model == REFLECTION:
            return f"{REFLECTION}, {lowpass}, {reflection}"
        if self.model == LOSSY_LINE:
            return f"{LOSSY_LINE}, {line}"
        if self.model == LINE_REFLECTION:
            limit = self._reflection_limit()[0]
            reflection += f" ({limit}, because the simulation has only {_MAX_UI} UI)" if limit else ""
            return f"{LINE_REFLECTION}, {line}, {reflection}"
        if self.model == CASCADE:
            return f"{CASCADE}, {self._describe_parts()}"
        if self.model in (CUSTOM, TOUCHSTONE):
            if self.channel_config(alpha) is None:
                return f"{self.model} without a file, so {LOWPASS}, {lowpass}"
            if self.model == CUSTOM:
                return f"{CUSTOM}, {self._custom_name}, {self._custom_details}"
            pairs = f", ports {self._s21.port_pairs}" if self._s21.port_pairs else ""
            return f"{TOUCHSTONE}, {self._s21_name}{pairs}, {self._s21_details}"
        return f"{LOWPASS}, {lowpass}"

    def active_config(self, alpha):
        """Return the channel in use, with the default low-pass model spelled out."""
        return self.channel_config(alpha) or ChannelConfig(mode="legacy_lowpass", alpha=alpha)

    def update_chart(self, alpha, cursor_stages, equalize):
        """Redraw the chart window if it is open. equalize applies the CTLE to a waveform."""
        if self._chart is not None and self._chart.isVisible():
            self._chart.show_channel(self.describe(alpha), self.active_config(alpha), cursor_stages, equalize)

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

    def settings(self):
        """Return the menu's settings as JSON-ready values, including the loaded files' data."""
        impulse = None
        if self._custom_channel is not None:
            source = self._custom_channel.impulse_source
            impulse = {
                "file_name": self._custom_name,
                "zero_index": source.impulse_zero_index,
                "values": list(source.values),
            }
        s_parameters = None
        if self._s21 is not None:
            s_parameters = _stored_file(self._s21, self._s21_name)
        return {
            "model": self.model,
            "reflection": self.strength,
            "reflection_delay_ui": self.delay_ui,
            "line_loss_db": self.loss_db,
            "line_rate": self._line_rate,
            "custom_impulse": impulse,
            "data_rate": self.rate,
            "s_parameters": s_parameters,
            "cascade": cascade_settings(self._cascade),
        }

    def restore(self, settings):
        """Apply checked values from settings()."""
        self._cascade = stored_cascade(settings["cascade"])
        impulse = settings["custom_impulse"]
        if impulse is None:
            self._set_custom(None, "", "")
        else:
            source = ImpulseSourceConfig(
                source_type="user_defined", length=None, amplitude=None,
                impulse_zero_index=impulse["zero_index"], values=impulse["values"],
            )
            self._set_custom(source, impulse["file_name"], f"{impulse['file_name']} (from a settings file)")
        self._select_silently(self.rate_combo, settings["data_rate"])
        self._set_line_rate(settings["line_rate"])
        stored = settings["s_parameters"]
        if stored is None:
            self._set_s21(None, "", "")
        else:
            self._set_s21(stored_s21(stored), stored["file_name"], f"{stored['file_name']} (from a settings file)")
        with self._silent():
            self.strength_row["slider"].setValue(round(settings["reflection"] * 1000))
            self.delay_row["slider"].setValue(round(settings["reflection_delay_ui"] * _DELAY_STEPS_PER_UI))
            self.loss_row["slider"].setValue(round(settings["line_loss_db"] * _LOSS_STEPS_PER_DB))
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
            loss, delay = self._line_now()
            limit, tip = self._reflection_limit()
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

    def _on_changed(self):
        self._sync()
        self.changed.emit()

    def _on_edit(self, row, scale):
        try:
            row["slider"].setValue(round(float(row["edit"].text()) * scale))
        except ValueError:
            pass
        self._sync()
