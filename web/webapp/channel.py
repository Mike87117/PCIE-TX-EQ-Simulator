"""The channel of a tab: its model with the settings, files and parts that belong to it."""

from dataclasses import replace

from pcie_eq.cascade import (
    EXAMPLES, FILE_FIELDS, FREQUENCY_LIMITS_GHZ, MAX_PARTS, OHM_LIMITS, PART_FIELDS, Part, calculate_cascade,
    cascade_channel, clean_name, describe_loss, loss_frequency, use_file,
)
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.channel_models import (
    ALL_RATES, CASCADE, CUSTOM, DEFAULT_DELAY_UI, DEFAULT_LOSS_DB, DEFAULT_RATES, DEFAULT_STRENGTH, DELAY_STEPS_PER_UI,
    LINE_REFLECTION, LOSSY_LINE, LOSS_STEPS_PER_DB, LOWPASS, MODELS, REFLECTION, TOUCHSTONE, ChannelSettings,
    default_cascade,
)
from pcie_eq.impulse_csv import load_impulse_csv
from pcie_eq.lossy_line import LOSS_LIMITS_DB
from pcie_eq.settings_format import stored_cascade, stored_impulse, stored_s21
from pcie_eq.touchstone import FULL_STOP, PORT_PAIRS, load_touchstone, s21_to_impulse
from webapp.controls import check, choice, file, note, slider, window

__all__ = ["SPB", "Channel"]

SPB = 32
_NO_FILE = "No file loaded. Using Low-pass."
_LINES = (LOSSY_LINE, LINE_REFLECTION)


def _clip(value, low, high):
    return min(max(value, low), high)


class Channel(ChannelSettings):
    """
    Changed by name. A change that does not work raises ValueError, and the caller then goes back to a copy.

    No attribute is changed in place, so copy.copy() keeps a state.
    """

    def __init__(self, rates):
        self._rates = rates
        self.rate = next(rate for rate in DEFAULT_RATES if rate in rates)
        self._custom_channel = self._s21 = self._s21_channel = None
        self._custom_name = self._custom_details = self._s21_name = self._s21_details = ""
        self._cascade = default_cascade(rates)
        # What the user should know about the last change, although it was made.
        self.message = ""
        self.reset()

    def reset(self):
        """Return to the low-pass model. The loaded files, the parts and the data rate are kept."""
        self.model, self._line_rate = LOWPASS, None
        self.strength, self.delay_ui, self.loss_db = DEFAULT_STRENGTH, DEFAULT_DELAY_UI, DEFAULT_LOSS_DB

    @property
    def symbol_rate(self):
        return self._rates[self.rate]

    # ---------- Controls ----------

    def controls(self):
        """Return the rows. Low-pass Alpha belongs to the tab, and comes between the first two and the others."""
        return [
            choice("model", "Channel Model", MODELS), choice("rate", "Data Rate", self._rates),
            window("view_channel", "View Channel"),
        ], [
            slider("loss", "Loss (dB)", *LOSS_LIMITS_DB, 1 / LOSS_STEPS_PER_DB, 1),
            check("keep_line", "Keep Line"), note("line_note"),
            slider("reflection", "Reflection", -0.5, 0.5, 0.001, 3),
            slider("delay", "Refl. Delay (UI)", 1.0, 16.0, 1 / DELAY_STEPS_PER_UI, 2),
            file("csv", "Load CSV...", ".csv,.txt"), note("csv_note"),
            file("s21", "Load S-params...", ".s2p,.s4p,.ts"), note("s21_note"),
            choice("port_pairs", "Port Pairs", PORT_PAIRS),
            {"kind": "parts", "name": "parts", "label": "Edit Parts"}, note("parts_note"),
        ]

    def settings(self):
        return {
            "model": self.model, "rate": self.rate, "loss": self.loss_db, "keep_line": self._line_rate is not None,
            "reflection": self.strength, "delay": self.delay_ui,
            "port_pairs": (self._s21.port_pairs if self._s21 else None) or PORT_PAIRS[0],
        }

    def hidden(self):
        """Return the names of the rows that the model does not use."""
        rows = {
            "alpha": self.uses_alpha,
            "loss": self.model in _LINES,
            "keep_line": self.model in _LINES,
            "line_note": self.model in _LINES and self._line_rate is not None,
            "reflection": self.model in (REFLECTION, LINE_REFLECTION),
            "delay": self.model in (REFLECTION, LINE_REFLECTION),
            "csv": self.model == CUSTOM,
            "csv_note": self.model == CUSTOM,
            "s21": self.model == TOUCHSTONE,
            "s21_note": self.model == TOUCHSTONE,
            "port_pairs": self.model == TOUCHSTONE and self._s21 is not None and self._s21.port_pairs is not None,
            "parts": self.model == CASCADE,
            "parts_note": self.model == CASCADE,
        }
        return [name for name, is_shown in rows.items() if not is_shown]

    @property
    def uses_alpha(self):
        """A file model without a file still uses the low-pass channel."""
        return self.model in (LOWPASS, REFLECTION) or (self.model == CUSTOM and self._custom_channel is None) or (
            self.model == TOUCHSTONE and self._s21 is None
        )

    # ---------- Changes ----------

    def change(self, name, value):
        """Return whether the setting belongs to the channel."""
        changes = {
            "model": self._set_model, "rate": self._set_rate, "keep_line": self._set_keep_line, "csv": self._load_csv,
            "s21": self._load_s21, "port_pairs": self._set_port_pairs, "parts": self._change_parts,
        }
        if name in changes:
            changes[name](value)
        elif name == "loss":
            self.loss_db = _clip(round(float(value) * LOSS_STEPS_PER_DB) / LOSS_STEPS_PER_DB, *LOSS_LIMITS_DB)
        elif name == "reflection":
            self.strength = _clip(round(float(value) * 1000) / 1000, -0.5, 0.5)
        elif name == "delay":
            self.delay_ui = _clip(round(float(value) * DELAY_STEPS_PER_UI) / DELAY_STEPS_PER_UI, 1.0, 16.0)
        else:
            return False
        return True

    def _set_model(self, model):
        if model not in MODELS:
            raise ValueError(f"Unknown model: {model}")
        self.model = model
        self._check_parts()

    def _set_rate(self, rate):
        if rate not in self._rates:
            raise ValueError(f"Unknown rate: {rate}")
        self.rate = rate
        self._check_parts()
        if self._s21 is None:
            return
        try:
            self._use_s21(self._s21, self._s21_name)
        except ValueError as error:
            if self.model == TOUCHSTONE:
                raise ValueError(f"{self._s21_name} cannot be used at {rate}. {error}") from error
            # A file that is not in use must not block the data rate, which also sets the reference CTLE.
            self.message = (
                f"{self._s21_name} cannot be used at {rate}. It is not in use now, so it was unloaded. "
                f"Undo brings it back. {error}"
            )
            self._s21, self._s21_name, self._s21_channel = None, "", None

    def _set_keep_line(self, is_kept):
        self._line_rate = self.rate if is_kept else None

    def _load_csv(self, upload):
        try:
            source = load_impulse_csv(upload["path"], SPB)
        except ValueError as error:
            raise ValueError(f"{upload['name']} was not loaded. {error}") from error
        self._use_impulse(source, upload["name"])

    def _use_impulse(self, source, name):
        self._custom_channel = ChannelConfig(mode="impulse_response", impulse_source=source)
        self._custom_name = name
        self._custom_details = f"{len(source.values) / SPB:.1f} UI, DC gain {sum(source.values):.3f}"

    def _load_s21(self, upload):
        try:
            self._use_s21(load_touchstone(upload["path"]), upload["name"])
        except ValueError as error:
            raise ValueError(f"{upload['name']} was not loaded. {error}") from error

    def _set_port_pairs(self, pairs):
        if self._s21 is not None and self._s21.port_pairs is not None:
            self._use_s21(self._s21.with_port_pairs(pairs), self._s21_name)

    def _use_s21(self, data, name):
        source = s21_to_impulse(data, self.symbol_rate, SPB)
        self._s21, self._s21_name, self._s21_details = data, name, self._describe_loss(data, self.symbol_rate / 2)
        self._s21_channel = ChannelConfig(mode="impulse_response", impulse_source=source)

    def use_stored(self, settings):
        """Use the checked channel of a settings file."""
        self.model, self.rate, self._line_rate = (settings[name] for name in ("model", "data_rate", "line_rate"))
        for name, field in (("loss", "line_loss_db"), ("reflection", "reflection"), ("delay", "reflection_delay_ui")):
            self.change(name, settings[field])
        self._cascade = stored_cascade(settings["cascade"])
        self._custom_channel, self._custom_name, self._custom_details = None, "", ""
        self._s21, self._s21_name, self._s21_details, self._s21_channel = None, "", "", None
        impulse, stored = settings["custom_impulse"], settings["s_parameters"]
        if impulse is not None:
            self._use_impulse(stored_impulse(impulse), impulse["file_name"])
        if stored is not None:
            self._use_s21(stored_s21(stored), stored["file_name"])

    def use_line(self, other, rate):
        """Use the line of a channel, which can be this one, at a data rate of this channel."""
        is_kept = other._line_rate is not None or ALL_RATES[other.line_rate] != self._rates[rate]
        self.model, self.loss_db, self.strength, self.delay_ui = other.model, other.loss_db, other.strength, other.delay_ui
        self._line_rate, self.message = other.line_rate if is_kept else None, ""
        self._set_rate(rate)

    # ---------- Parts ----------

    def _check_parts(self):
        """Parts that were kept from another data rate may not work at this one."""
        if self.model == CASCADE:
            try:
                cascade_channel(self._cascade, self.symbol_rate, SPB)
            except ValueError as error:
                raise ValueError(f"The parts cannot be used at {self.rate}. {error}") from error

    def _change_parts(self, change):
        try:
            cascade = self._changed_cascade(**change)
            cascade_channel(cascade, self.symbol_rate, SPB)
        except (ValueError, OSError) as error:
            raise ValueError(f"The parts were not changed. {error}") from error
        if cascade != self._cascade:
            self._cascade = cascade

    def _changed_cascade(self, action, row=0, field="", value=None, path="", name=""):
        cascade, parts = self._cascade, list(self._cascade.parts)
        if action == "example":
            return EXAMPLES.get(value, cascade)
        if action == "value":
            limits = {
                "loss_frequency_ghz": ("Loss Given at (GHz)", FREQUENCY_LIMITS_GHZ),
                "termination_ohm": ("Termination (Ω)", OHM_LIMITS),
            }
            return replace(cascade, **{field: _number(value, *limits[field])})
        if action == "add":
            parts.append(Part("New Part", 1.0, delay_ps=100.0))
        elif action == "delete" and len(parts) > 1:
            del parts[row]
        elif action == "up" and row > 0:
            parts[row - 1], parts[row] = parts[row], parts[row - 1]
        elif action == "file":
            parts[row] = use_file(parts[row], name, load_touchstone(path))
        elif action == "line":
            old = parts[row]
            parts[row] = Part(old.name, 1.0, delay_ps=100.0, c_in_ff=old.c_in_ff, c_out_ff=old.c_out_ff)
        elif action == "cell" and field == "name":
            parts[row] = replace(parts[row], name=clean_name(value) or parts[row].name)
        elif action == "cell":
            heading, limits = next((heading, limits) for heading, known, limits in PART_FIELDS if known == field)
            parts[row] = replace(parts[row], **{field: round(_number(value, heading, limits), 3)})
        return replace(cascade, parts=tuple(parts))

    def parts(self):
        """Return what the page shows about the parts, or None if they are not in use."""
        if self.model != CASCADE:
            return None
        cascade, nyquist = self._cascade, self.symbol_rate / 2
        losses, summary = describe_loss(cascade, nyquist)
        return {
            "example": next((name for name, parts in EXAMPLES.items() if parts == cascade), ""),
            "examples": list(EXAMPLES),
            "values": [
                {"field": "loss_frequency_ghz", "label": "Loss Given at (GHz)", "text": f"{cascade.loss_frequency_ghz:g}"},
                {"field": "termination_ohm", "label": "Termination (Ω)", "text": f"{cascade.termination_ohm:g}"},
            ],
            "headings": ["Part", *(heading for heading, _, _ in PART_FIELDS), f"At {loss_frequency(cascade, nyquist) / 1e9:.4g} GHz (dB)"],
            "rows": [
                {
                    "file": part.file_name,
                    "cells": [{"field": "name", "text": part.name}, *(
                        # A file has these values itself.
                        {"field": None, "text": "file"} if part.data is not None and field in FILE_FIELDS
                        else {"field": field, "text": f"{getattr(part, field):g}"} for _, field, _ in PART_FIELDS
                    )],
                    "loss": f"{loss:.1f}",
                } for part, loss in zip(cascade.parts, losses)
            ],
            "can_add": len(cascade.parts) < MAX_PARTS,
            "summary": summary,
        }

    # ---------- Results ----------

    def notes(self):
        notes = {"line_note": "", "csv_note": _NO_FILE, "s21_note": _NO_FILE, "parts_note": ""}
        if self.model in _LINES and self._line_rate is not None:
            loss, delay = self.line_now()
            text = f"Set at {self._line_rate}. At {self.rate}: {loss:.1f} dB"
            if self.model == LINE_REFLECTION:
                limit = self.reflection_limit()[0]
                text += f", {delay:.2f} UI" + (f" ({limit})" if limit else "")
            notes["line_note"] = text
        if self._custom_channel is not None:
            notes["csv_note"] = f"{self._custom_name} ({self._custom_details})"
        if self._s21 is not None:
            notes["s21_note"] = f"{self._s21_name} ({self._s21_details})"
        if self.model == CASCADE:
            count = len(self._cascade.parts)
            loss = self._describe_loss(calculate_cascade(self._cascade), self.symbol_rate / 2)
            notes["parts_note"] = f"{count} part{'s' if count > 1 else ''}, {loss}"
        return notes

    def _describe_loss(self, data, nyquist):
        # The eye looks smaller than with complete data if the file ends early.
        is_limited = data.frequency_hz[-1] < FULL_STOP * self.symbol_rate
        return f"{data.loss_db(nyquist):.1f} dB at {nyquist / 1e9:g} GHz" + (", limited data" if is_limited else "")


def _number(text, heading, limits):
    try:
        value = float(text)
    except ValueError:
        value = float("nan")
    if not limits[0] <= value <= limits[1]:
        raise ValueError(f"{heading} must be a number from {limits[0]:g} to {limits[1]:g}.")
    return value
