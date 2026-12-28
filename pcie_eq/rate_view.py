"""One lossy line at several data rates, as a table. The desktop program and the web page both use it."""

from dataclasses import dataclass, replace
from math import sqrt

from pcie_eq.channel_models import ALL_RATES, NRZ_RATES, PAM4_RATES
from pcie_eq.crosstalk import NEAR_END
from pcie_eq.eq_search import search_key
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI, MAX_JITTER_RMS_UI
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.preset_view import ctle_name, preset_name
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle
from pcie_eq.result_texts import format_rate, format_rms, target_name
from pcie_eq.statistical_eye import DEFAULT_TARGET

__all__ = [
    "BELOW_LIMITS", "CLOSED", "KEEP_JITTER_TIP", "KEEP_NOISE_TIP", "MAX_NOISE_RMS", "NO_LINE", "OPEN", "RATE_COLUMNS", "RateCase",
    "can_apply", "describe_rates", "describe_tab", "make_cases", "rate_headers", "rate_row",
]

# The largest noise that a tab can have.
MAX_NOISE_RMS = 0.2
# The search tries all values.
_ANY_ADC_DB = -6
# What the last column of a row says.
OPEN, BELOW_LIMITS, CLOSED = "open", "below limits", "closed"
RATE_COLUMNS = 9
KEEP_NOISE_TIP = (
    "On: the noise of each tab keeps its density, so a receiver with a higher data rate and a larger\n"
    "bandwidth gets more of it: 1.41 times the noise at twice the rate.\n"
    "The setting of a tab belongs to the data rate that is selected there.\n"
    "Off: the noise is the same at every rate."
)
KEEP_JITTER_TIP = (
    "On: the jitter of each tab keeps its time in ps, so it is a larger part of a UI at a higher rate.\n"
    "The setting of a tab belongs to the data rate that is selected there.\n"
    "Off: the jitter is the same part of a UI at every rate."
)
NO_LINE = (
    "The channel of the {} tab is not a lossy line.\n"
    "Select Lossy Line or Lossy Line + Reflection as its Channel Model."
)


@dataclass(frozen=True)
class RateCase:
    """One data rate with the present settings."""
    rate: str
    loss_db: float
    config: NrzSimulationConfig | Pam4SimulationConfig
    symbol_rate: float
    target: float
    key: tuple

    @property
    def is_too_much_jitter(self):
        """The simulation cannot have this jitter. The eye is closed at its limit already, even without a line."""
        return self.config.jitter_rms > MAX_JITTER_RMS_UI

    @property
    def is_beyond_model(self):
        """The simulation cannot have this DJ or DCD. The eye may still be open, so the result is not known."""
        return self.config.jitter_dj > MAX_DJ_UI or self.config.jitter_dcd > MAX_DCD_UI

    @property
    def can_be_searched(self):
        return not self.is_too_much_jitter and not self.is_beyond_model

    @property
    def is_pam4(self):
        return isinstance(self.config, Pam4SimulationConfig)


def make_cases(line, tabs, keeps_noise_density, keeps_jitter_time):
    """
    Return a RateCase for each data rate with a reference CTLE, or an empty list if the line is no lossy line.

    line is the ChannelSettings with the line. tabs holds the NRZ and the PAM4 tab as (name, config, data rate).
    """
    if line.line_loss_db is None:
        return []
    cases = []
    for (name, config, own_rate), rates in zip(tabs, (NRZ_RATES, PAM4_RATES)):
        for rate, symbol_rate in rates.items():
            if rate not in REFERENCE_CTLE_RATES:
                continue
            loss_db, channel = line.line_at(symbol_rate)
            ratio = symbol_rate / rates[own_rate]
            jitter_ratio = ratio if keeps_jitter_time else 1.0
            at_rate = replace(
                config, channel=channel, reference_ctle=ReferenceCtle(rate, _ANY_ADC_DB),
                noise_rms=config.noise_rms * (sqrt(ratio) if keeps_noise_density else 1.0),
                jitter_rms=config.jitter_rms * jitter_ratio,
                jitter_dj=config.jitter_dj * jitter_ratio, jitter_dcd=config.jitter_dcd * jitter_ratio,
            )
            target = DEFAULT_TARGET[name]
            # A value that was converted to another rate and back can differ in its last digit.
            rounded = replace(at_rate, **{
                field: round(getattr(at_rate, field), 9) for field in ("noise_rms", "jitter_rms", "jitter_dj", "jitter_dcd")
            })
            cases.append(RateCase(rate, loss_db, at_rate, symbol_rate, target, search_key(rounded, target)))
    return cases


def can_apply(case):
    """Return whether a tab can have the noise of a case."""
    return case.config.noise_rms <= MAX_NOISE_RMS


# ---------- Texts ----------

def _picoseconds(jitter_rms, symbol_rate):
    return f"{jitter_rms / symbol_rate * 1e12:.3f} ps"


def _bounded_jitter(config, symbol_rate):
    """Return a text for the DJ and one for the DCD, without those that are off."""
    return [
        f"{name} {format_rms(value)} UI ({_picoseconds(value, symbol_rate)})"
        for name, value in (("DJ", config.jitter_dj), ("DCD", config.jitter_dcd)) if value > 0.0
    ]


def _noise_density(noise_rms, symbol_rate, spb, level_mv):
    """The noise is spread evenly up to half of the sample rate."""
    return f"{noise_rms * level_mv / sqrt(symbol_rate * spb / 2) * 1e6:.1f} nV/sqrt(Hz)"


def describe_tab(name, config, rate, level_mv):
    """Return the settings that a tab gives to its data rates."""
    symbol_rate = ALL_RATES[rate]
    crosstalk = "no crosstalk"
    if config.crosstalk is not None:
        kind = "near-end" if config.crosstalk.kind == NEAR_END else "far-end"
        crosstalk = f"{kind} crosstalk {config.crosstalk.strength:.3f}"
    density = _noise_density(config.noise_rms, symbol_rate, config.spb, level_mv)
    bounded = "".join(f"{text}, " for text in _bounded_jitter(config, symbol_rate))
    return (
        f"{name} tab at {rate}: noise {format_rms(config.noise_rms)} ({density}), "
        f"jitter {format_rms(config.jitter_rms)} UI ({_picoseconds(config.jitter_rms, symbol_rate)}), {bounded}{crosstalk}, "
        f"{len(config.dfe_taps)} DFE taps"
    )


def rate_headers(units):
    return [
        "Data Rate", "Line Loss (dB)", "Noise (RMS)", "Jitter (RMS)", "Best Preset", "CTLE", f"Height{units.voltage_unit}",
        f"Width{units.time_unit}", "Eye",
    ]


def rate_row(case, found, units, is_in_use, line):
    """
    Return the texts of a row, its tooltip, and OPEN, BELOW_LIMITS, CLOSED or None for the last column.

    found is the best FoundSetting, or None while it is not known. units are those of the data rate of the case.
    """
    noise, jitter = case.config.noise_rms, case.config.jitter_rms
    texts, tip, state = [case.rate, f"{case.loss_db:.1f}"], "", None
    texts.append(f"{noise:.4f}" if noise > 0.0 else "none")
    texts.append(f"{jitter:.4f} UI = {_picoseconds(jitter, case.symbol_rate)}" if jitter > 0.0 else "none")
    target = target_name(case.target)
    if case.is_too_much_jitter:
        texts += ["-", "-", "closed", "closed", f"Closed at {target}"]
        tip = f"More than {MAX_JITTER_RMS_UI:g} UI of jitter closes the eye with every setting, so none was tried."
        state = CLOSED
    elif case.is_beyond_model:
        texts += ["-", "-", "-", "-", "Not calculated"]
        tip = f"The simulation can have a DJ and a DCD of at most {MAX_DJ_UI:g} UI each, so this rate was not tried."
    elif found is not None:
        is_open = found.opening.height > 0.0
        texts += [
            preset_name(found.result), ctle_name(found.result), *units.opening_cells(found.opening),
            f"Closed at {target}" if not is_open
            else f"Open at {target}" if not units.has_limits
            else f"{'Passes' if units.passes(found.opening) else 'Below limits'} at {target}",
        ]
        tip = "\n".join(filter(None, (
            f"Error rate at the sampling phase: {format_rate(found.opening.error_rate)}",
            units.verdict(found.opening, case.target),
        )))
        tab = "PAM4" if case.is_pam4 else "NRZ"
        if is_in_use:
            tip += f"\nIn use in the {tab} tab."
        elif can_apply(case):
            tip += f"\nClick to use it in the {tab} tab."
        else:
            tip += f"\nThe {tab} tab can have a noise of at most {MAX_NOISE_RMS:g}, so this row cannot be used there."
        state = CLOSED if not is_open else BELOW_LIMITS if units.is_below_limits(found.opening, case.target) else OPEN
    limit = line.explain_reflection_limit(case.symbol_rate)
    tip = "\n".join(filter(None, (tip, ", ".join(_bounded_jitter(case.config, case.symbol_rate)), limit)))
    return texts + [""] * (RATE_COLUMNS - len(texts)), tip, state


def describe_rates(cases, results, units_at):
    """Return the lines about finished cases. results holds the FoundSetting or None of each, by its data rate."""
    opened = [case.rate for case in cases if case.can_be_searched and results[case.rate].opening.height > 0.0]
    unknown = [case.rate for case in cases if case.is_beyond_model and not case.is_too_much_jitter]
    closed = [case.rate for case in cases if case.rate not in (*opened, *unknown)]
    parts = [
        f"{word} at {', '.join(rates)}"
        for word, rates in (("open", opened), ("closed", closed), ("not calculated", unknown)) if rates
    ]
    below = [
        case.rate for case in cases
        if case.rate in opened and units_at(case.rate).is_below_limits(results[case.rate].opening, case.target)
    ]
    return [
        f"The eye is {', and '.join(parts)}.", *([f"It is below the limits at {', '.join(below)}."] if below else []),
    ]
