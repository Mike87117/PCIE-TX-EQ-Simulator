"""The channel models of the tabs and their rules, without an interface. The desktop program and the web page use them."""

import math

import numpy as np

from pcie_eq.cascade import EXAMPLES, calculate_cascade, cascade_channel, part_ends
from pcie_eq.channel_config import ChannelConfig
from pcie_eq.impulse_csv import MAX_SAMPLES
from pcie_eq.impulse_source import ImpulseSourceConfig
from pcie_eq.lossy_line import build_lossy_line, loss_at_ratio

__all__ = [
    "ALL_RATES", "CASCADE", "CUSTOM", "DEFAULT_DELAY_UI", "DEFAULT_LOSS_DB", "DEFAULT_RATES", "DEFAULT_STRENGTH",
    "DELAY_STEPS_PER_UI", "LINE_REFLECTION", "LOSSLESS", "LOSSY_LINE", "LOSS_STEPS_PER_DB", "LOWPASS", "MAX_UI",
    "MODELS", "NRZ_RATES", "PAM4_RATES", "REFLECTION", "TOUCHSTONE", "ChannelSettings", "build_line_reflection_channel",
    "build_reflection_channel", "default_cascade", "describe_reflection_limit",
]

LOWPASS = "Low-pass"
LOSSLESS = "Lossless"
REFLECTION = "Low-pass + Reflection"
LOSSY_LINE = "Lossy Line"
LINE_REFLECTION = "Lossy Line + Reflection"
CUSTOM = "Custom Impulse (CSV)"
TOUCHSTONE = "S-parameters (.s2p, .s4p)"
CASCADE = "Cascaded Parts"
MODELS = (LOWPASS, LOSSLESS, REFLECTION, LOSSY_LINE, LINE_REFLECTION, CUSTOM, TOUCHSTONE, CASCADE)

# Data rates and their symbols per second. PAM4 sends two bits with each symbol.
NRZ_RATES = {"2.5 GT/s": 2.5e9, "5 GT/s": 5e9, "8 GT/s": 8e9, "16 GT/s": 16e9, "32 GT/s": 32e9}
PAM4_RATES = {"64 GT/s": 32e9, "128 GT/s": 64e9}
# The names differ, so a line of one tab can be kept in the other tab.
ALL_RATES = {**NRZ_RATES, **PAM4_RATES}
DEFAULT_RATES = ("16 GT/s", "64 GT/s")

DEFAULT_STRENGTH = 0.2
DEFAULT_DELAY_UI = 3.0
DELAY_STEPS_PER_UI = 4
DEFAULT_LOSS_DB = 15.0
LOSS_STEPS_PER_DB = 2
# Samples per UI of the simulation.
_SPB = 32
# The low-pass response is cut where the remaining tail sums to less than this.
_TAIL = 1e-6
# np.convolve becomes about 50 times slower beyond roughly 10000 points, which freezes the
# sliders. This limit only matters for alpha below 0.0017; at 0.001 the lost tail is 0.03%.
_MAX_LOWPASS_LENGTH = 8192
MAX_UI = MAX_SAMPLES // _SPB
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
    line = build_lossy_line(loss_db, _SPB, rate_ratio).impulse_source
    return _with_reflection(line.values, strength, delay_samples, line.impulse_zero_index)


def describe_reflection_limit(loss_db, strength, delay_ui, ratio):
    """
    Tell what is missing of the reflection of a line that is used at ratio times the symbol rate of its settings.

    A kept line can have a very late reflection at a higher rate, but the channel has at most MAX_SAMPLES.
    Return a word and an explanation, or two empty texts.
    """
    if strength == 0.0:
        return "", ""
    delay = delay_ui * ratio
    size = np.abs(build_lossy_line(loss_db, _SPB, ratio).impulse_source.values)
    missing = size[max(0, MAX_SAMPLES - round(delay * _SPB)):].sum() / size.sum()
    if missing > 1.0 - _MAX_CUT:
        return "left out", (
            f"The reflection comes {delay:.2f} UI late. The simulation has only {MAX_UI} UI, so it is left out."
        )
    if missing > _MAX_CUT:
        return "cut", (
            f"The reflection comes {delay:.2f} UI late. The simulation has only {MAX_UI} UI, so its end is cut off."
        )
    return "", ""


def default_cascade(rates):
    """The parts that a new window starts with. The PAM4 rates have no published budget for each part."""
    return EXAMPLES["PCIe 4.0 Budget, 28 dB" if rates is NRZ_RATES else "PCIe 5.0 Budget, 36 dB"]


class ChannelSettings:
    """
    What the settings of a channel mean. A subclass keeps them.

    It has the model, the rate, the symbol_rate, the strength and delay_ui of the reflection, and the loss_db of the
    line. _line_rate is the data rate of a kept line, or None. _custom_channel, _s21 and _s21_channel are None without a
    file, and have a name and details for a description. _cascade holds the parts.
    """

    @property
    def s_parameters(self):
        """Return (S21Data, name) if the channel in use is an S-parameter file or has several parts, or None."""
        if self.model == CASCADE:
            return calculate_cascade(self._cascade), CASCADE
        return (self._s21, self._s21_name) if self.model == TOUCHSTONE and self._s21 is not None else None

    @property
    def part_ends(self):
        """Return (name, end as a fraction of the channel's delay) of each part in use."""
        if self.model != CASCADE:
            return []
        return [(part.name, end) for part, end in zip(self._cascade.parts, part_ends(self._cascade))]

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
        return self.symbol_rate / ALL_RATES[self.line_rate]

    def line_now(self):
        """Return the loss and the reflection delay at the selected data rate."""
        return loss_at_ratio(self.loss_db, self._rate_ratio), self.delay_ui * self._rate_ratio

    def reflection_limit(self, ratio=None):
        """
        Tell what is missing of the reflection of a line at ratio times its symbol rate, or at the selected rate.

        A kept line can have a very late reflection at a higher rate, but the channel has at most MAX_SAMPLES.
        Return a word and an explanation, or two empty texts.
        """
        if self.model != LINE_REFLECTION:
            return "", ""
        return describe_reflection_limit(
            self.loss_db, self.strength, self.delay_ui, self._rate_ratio if ratio is None else ratio
        )

    def explain_reflection_limit(self, symbol_rate):
        """Return what is missing of the reflection at any symbol rate per second, or "" for nothing."""
        return self.reflection_limit(symbol_rate / ALL_RATES[self.line_rate])[1]

    def describe_line(self):
        """Return the settings of the line, at the data rate that they belong to."""
        text = f"{self.loss_db:.1f} dB at {self.line_rate}"
        if self.model == LINE_REFLECTION:
            text += f", reflection {self.strength:+.3f} after {self.delay_ui:.2f} UI"
        return text

    def line_at(self, symbol_rate):
        """Return the loss and the channel of the line at any symbol rate per second."""
        ratio = symbol_rate / ALL_RATES[self.line_rate]
        return loss_at_ratio(self.loss_db, ratio), self.line_channel(self.loss_db, ratio)

    def line_channel(self, loss_db, ratio=None):
        """
        Return the channel with another loss setting, and with the reflection if the model has one.

        It is used at ratio times the symbol rate of the setting, or at the selected data rate for None.
        """
        ratio = self._rate_ratio if ratio is None else ratio
        if self.model == LINE_REFLECTION:
            delay = max(1, round(self.delay_ui * ratio * _SPB))
            return build_line_reflection_channel(loss_db, self.strength, delay, ratio)
        return build_lossy_line(loss_db, _SPB, ratio)

    def channel_config(self, alpha):
        """Return the channel for the pipeline. None means the default low-pass model."""
        if self.model == LOSSLESS:
            return ChannelConfig(mode="none")
        if self.model == REFLECTION:
            return build_reflection_channel(alpha, self.strength, round(self.delay_ui * _SPB))
        if self.model in (LOSSY_LINE, LINE_REFLECTION):
            return self.line_channel(self.loss_db)
        if self.model == CUSTOM:
            return self._custom_channel
        if self.model == TOUCHSTONE:
            return self._s21_channel
        if self.model == CASCADE:
            return cascade_channel(self._cascade, self.symbol_rate, _SPB)
        return None

    def describe(self, alpha):
        if self.model == LOSSLESS:
            return LOSSLESS
        if self.model == REFLECTION:
            return f"{alpha:.3f}, {self.strength:+.3f} @ {self.delay_ui:.2f} UI"
        if self.model == LINE_REFLECTION:
            loss, delay = self.line_now()
            limit = self.reflection_limit()[0]
            return f"{loss:.1f} dB, {self.strength:+.3f} @ {delay:.2f} UI" + (f" ({limit})" if limit else "")
        if self.model == LOSSY_LINE:
            return f"Line, {self.line_now()[0]:.1f} dB"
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
        lowpass, (loss, delay) = f"alpha {alpha:.3f}", self.line_now()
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
            limit = self.reflection_limit()[0]
            reflection += f" ({limit}, because the simulation has only {MAX_UI} UI)" if limit else ""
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
