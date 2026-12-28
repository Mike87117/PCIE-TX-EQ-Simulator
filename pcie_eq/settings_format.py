"""
The settings file: its format, the checks of a loaded file, and what is stored of a channel. Without an interface.

The desktop program and the web page write the same files, so each one can open those of the other. A file holds the
inputs of both tabs, including the random patterns and the loaded channels, so that it gives the same results on another
computer.
"""

import json
import os

import numpy as np

from pcie_eq.cascade import (
    CAPACITANCE_LIMITS_FF, DELAY_LIMITS_PS, FREQUENCY_LIMITS_GHZ, LOSS_LIMITS_DB as PART_LOSS_LIMITS_DB, MAX_NAME,
    MAX_PARTS, OHM_LIMITS, Cascade, Part, calculate_cascade, cascade_channel,
)
from pcie_eq.channel_models import (
    CASCADE, CUSTOM, DEFAULT_LOSS_DB, LINE_REFLECTION, LOSSLESS, LOSSY_LINE, LOWPASS, NRZ_RATES, PAM4_RATES, REFLECTION,
    TOUCHSTONE, default_cascade,
)
from pcie_eq.crosstalk import FAR_END, MAX_STRENGTH, NEAR_END
from pcie_eq.eye_units import DEFAULT_LIMITS, DEFAULT_SWING_MV, MAX_HEIGHT_MV, MAX_WIDTH_UI, NO_LIMIT, RATES, SWING_LIMITS_MV
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI, MAX_JITTER_RMS_UI
from pcie_eq.impulse_csv import MAX_ABS_SUM, MAX_SAMPLES
from pcie_eq.impulse_source import ImpulseSourceConfig
from pcie_eq.lossy_line import LOSS_LIMITS_DB
from pcie_eq.nrz_patterns import NRZ_PATTERNS, RANDOM_PATTERN
from pcie_eq.pam4_rx import PAM4_LEVELS
from pcie_eq.pcie6_dfe import PCIE6_TAPS
from pcie_eq.reference_ctle import ADC_LIMITS_DB, ReferenceCtle
from pcie_eq.sampling import sampling_phase_count
from pcie_eq.touchstone import MAX_POINTS, PORT_PAIRS, check_s21, s21_to_impulse
from pcie_eq.tx_eq import (
    NRZ_LOWEST_CM1, PCIE_GEN6_PRESET_TAP_TABLE, PCIE_PRESET_DB_TABLE, constrain_nrz_taps, db_to_taps,
)

__all__ = [
    "CROSSTALK_KINDS", "CUSTOM_PRESET", "DEFAULT_ADC_DB", "DEFAULT_CROSSTALK", "EYE_MODES", "FILE_NAME", "FORMAT",
    "MAX_FILE_BYTES", "NO_CROSSTALK", "PCIE_REFERENCE", "RX_VIEWS", "SIMPLIFIED", "SYMBOL_COUNT", "VERSION",
    "channel_settings", "check_settings", "pam4_from_digits", "pam4_to_digits", "read_settings", "settings_text",
    "stored_cascade", "stored_impulse", "stored_limits", "stored_s21", "units_settings",
]

FORMAT = "pcie-tx-eq-simulator-settings"
VERSION = 17
FILE_NAME = "pcie_eq_settings.json"
# The model name of version 5, which had only two-port files.
TOUCHSTONE_V5 = "S-parameters (.s2p)"
# Two four-port files with the most points need about 27 MB, and the files of the parts of both tabs about 14 MB.
MAX_FILE_BYTES = 60_000_000
# Samples per UI, and symbols in one waveform.
_SPB = 32
SYMBOL_COUNT = 512
# Resampling a CSV file can round its sum slightly past the loader's limit.
MAX_IMPULSE_SUM = MAX_ABS_SUM * (1 + 1e-9)

# Names in the file.
CUSTOM_PRESET = "Custom"
RX_VIEWS = ("Channel (Before RX EQ)", "CTLE", "DFE (Sample Margin)")
EYE_MODES = ("raw", "centered")
NO_CROSSTALK = "none"
CROSSTALK_KINDS = (NO_CROSSTALK, FAR_END, NEAR_END)
DEFAULT_CROSSTALK = 0.02
SIMPLIFIED, PCIE_REFERENCE = "simplified", "pcie_reference"
# Valid at every data rate that has a reference CTLE.
DEFAULT_ADC_DB = -6


# ---------- Channels ----------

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


# The settings of a part that are stored as they are.
_PART_VALUES = ("name", "loss_db", "impedance_ohm", "delay_ps", "c_in_ff", "c_out_ff")


def _cascade_settings(cascade):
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


def channel_settings(channel):
    """Return the settings of a ChannelSettings as JSON-ready values, including the loaded files' data."""
    impulse = None
    if channel._custom_channel is not None:
        source = channel._custom_channel.impulse_source
        impulse = {
            "file_name": channel._custom_name,
            "zero_index": source.impulse_zero_index,
            "values": list(source.values),
        }
    return {
        "model": channel.model,
        "reflection": channel.strength,
        "reflection_delay_ui": channel.delay_ui,
        "line_loss_db": channel.loss_db,
        "line_rate": channel._line_rate,
        "custom_impulse": impulse,
        "data_rate": channel.rate,
        "s_parameters": None if channel._s21 is None else _stored_file(channel._s21, channel._s21_name),
        "cascade": _cascade_settings(channel._cascade),
    }


def stored_impulse(stored):
    """Return the impulse response of checked "custom_impulse" settings."""
    return ImpulseSourceConfig(
        source_type="user_defined", length=None, amplitude=None, impulse_zero_index=stored["zero_index"],
        values=stored["values"],
    )


# ---------- Other values ----------

def pam4_to_digits(symbols):
    """Symbols are stored as the digits 0 to 3, from the lowest level to the highest."""
    levels = np.abs(np.subtract.outer(symbols, PAM4_LEVELS)).argmin(axis=1)
    return "".join(map(str, levels.tolist()))


def pam4_from_digits(digits):
    return np.asarray(PAM4_LEVELS)[np.array(list(map(int, digits)))]


def units_settings(swing_mv, limits):
    return {
        "tx_swing_mv": swing_mv,
        "eye_limits": {rate: {"height_mv": height, "width_ui": width} for rate, (height, width) in limits.items()},
    }


def stored_limits(settings):
    return {rate: (settings["eye_limits"][rate]["height_mv"], settings["eye_limits"][rate]["width_ui"]) for rate in RATES}


# ---------- Checks ----------

def _plain(text, length):
    """Text from a file, made safe for labels: Qt would show HTML tags as formatting."""
    return "".join(c if c.isprintable() and c != "<" else "_" for c in text[:length])


def _number(low, high):
    def check(value, name):
        # The comparison also rejects NaN and infinity.
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"{name} must be a number from {low:g} to {high:g}.")
        return float(value)
    return check


def _whole_number(low, high):
    def check(value, name):
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} must be a whole number from {low} to {high}.")
        return value
    return check


def _choice(*options):
    def check(value, name):
        if type(value) is not str or value not in options:
            raise ValueError(f"{name} must be one of: {', '.join(options)}.")
        return value
    return check


def _optional(check):
    return lambda value, name: None if value is None else check(value, name)


def _digits(count, allowed):
    def check(value, name):
        if type(value) is not str or len(value) != count or not set(value) <= set(allowed):
            raise ValueError(f"{name} must be a text of {count} digits, each one of {allowed}.")
        return value
    return check


def _section(fields):
    def check(value, name):
        prefix = f"{name}." if name else ""
        if type(value) is not dict:
            raise ValueError(f"{name or 'The file'} must be a JSON object.")
        for key in fields:
            if key not in value:
                raise ValueError(f"{prefix}{key} is missing.")
        for key in value:
            if key not in fields:
                raise ValueError(f"{prefix}{_plain(key, 60)} is not a known setting.")
        return {key: field(value[key], prefix + key) for key, field in fields.items()}
    return check


def _dfe_taps(*counts):
    def check(value, name):
        if type(value) is not list or len(value) not in counts:
            raise ValueError(f"{name} must be a list of {' or '.join(map(str, counts))} numbers.")
        return [_number(-0.5, 0.5)(tap, f"{name}[{i}]") for i, tap in enumerate(value)]
    return check


def _impulse(value, name):
    """A loaded impulse response, or None. The limits are those of the CSV loader."""
    if value is None:
        return None
    if type(value) is dict and type(value.get("file_name")) is not str:
        raise ValueError(f"{name}.file_name must be a text.")
    impulse = _section({
        "file_name": lambda text, _: _plain(text, 255),
        "zero_index": _number(0, MAX_SAMPLES - 1),
        "values": lambda values, _: values,
    })(value, name)
    values = impulse["values"]
    if type(values) is not list or not 1 <= len(values) <= MAX_SAMPLES:
        raise ValueError(f"{name}.values must be a list of 1 to {MAX_SAMPLES} numbers.")
    check = _number(-MAX_IMPULSE_SUM, MAX_IMPULSE_SUM)
    values = [check(number, f"{name}.values[{i}]") for i, number in enumerate(values)]
    if not 0 < sum(map(abs, values)) <= MAX_IMPULSE_SUM:
        raise ValueError(f"The sizes of {name}.values must add up to more than 0 and at most {MAX_ABS_SUM:g}.")
    if not impulse["zero_index"].is_integer() or impulse["zero_index"] >= len(values):
        raise ValueError(f"{name}.zero_index must be a position in {name}.values.")
    return {**impulse, "zero_index": int(impulse["zero_index"]), "values": tuple(values)}


def _number_list(low, high):
    def check(values, name):
        if type(values) is not list or len(values) > MAX_POINTS:
            raise ValueError(f"{name} must be a list of at most {MAX_POINTS} numbers.")
        return [_number(low, high)(number, f"{name}[{i}]") for i, number in enumerate(values)]
    return check


def _s_parameters(value, name):
    """Loaded S-parameters, or None."""
    if value is None:
        return None
    if type(value) is dict and type(value.get("file_name")) is not str:
        raise ValueError(f"{name}.file_name must be a text.")
    stored = _section({
        "file_name": lambda text, _: _plain(text, 255),
        "frequency_hz": _number_list(0.0, 1e13),
        "port_pairs": lambda pairs, field: None if pairs is None else _choice(*PORT_PAIRS)(pairs, field),
        "curves": lambda curves, _: curves,
        "reflections": lambda ends, _: ends,
        "reference_ohm": _optional(_number(1e-3, 1e6)),
    })(value, name)
    count = 1 if stored["port_pairs"] is None else 2
    size = len(stored["frequency_hz"])
    check = _section({"real": _number_list(-2.0, 2.0), "imag": _number_list(-2.0, 2.0)})

    def curves(values, length, field):
        if type(values) is not list or len(values) != length:
            raise ValueError(f"{field} must be a list of {length}.")
        checked = [check(curve, f"{field}[{i}]") for i, curve in enumerate(values)]
        if any(len(part) != size for curve in checked for part in curve.values()):
            raise ValueError(f"The lists in {name} must have equal lengths.")
        return checked

    stored["curves"] = curves(stored["curves"], count, f"{name}.curves")
    ends = stored["reflections"]
    if (ends is None) != (stored["reference_ohm"] is None):
        raise ValueError(f"{name}.reflections and {name}.reference_ohm belong together.")
    if ends is not None:
        if type(ends) is not list or len(ends) != count:
            raise ValueError(f"{name}.reflections must be a list of {count}.")
        stored["reflections"] = [curves(pair, 2, f"{name}.reflections[{i}]") for i, pair in enumerate(ends)]
    return stored


def _parts(value, name):
    if type(value) is not list or not 1 <= len(value) <= MAX_PARTS:
        raise ValueError(f"{name} must be a list of 1 to {MAX_PARTS} parts.")
    for index, part in enumerate(value):
        if type(part) is dict and type(part.get("name")) is not str:
            raise ValueError(f"{name}[{index}].name must be a text.")
    check = _section({
        "name": lambda text, _: _plain(text, MAX_NAME),
        "loss_db": _number(*PART_LOSS_LIMITS_DB),
        "impedance_ohm": _number(*OHM_LIMITS),
        "delay_ps": _number(*DELAY_LIMITS_PS),
        "c_in_ff": _number(*CAPACITANCE_LIMITS_FF),
        "c_out_ff": _number(*CAPACITANCE_LIMITS_FF),
        "s_parameters": _s_parameters,
    })
    parts = [check(part, f"{name}[{index}]") for index, part in enumerate(value)]
    for index, part in enumerate(parts):
        file = part["s_parameters"]
        if file is not None and (file["port_pairs"] is not None or file["reflections"] is None):
            raise ValueError(f"{name}[{index}].s_parameters must have reflections and no port pairs.")
    return parts


def _channel(rates):
    section = _section({
        "model": _choice(LOWPASS, LOSSLESS, REFLECTION, LOSSY_LINE, LINE_REFLECTION, CUSTOM, TOUCHSTONE, CASCADE),
        "lowpass_alpha": _number(0.001, 0.3),
        "reflection": _number(-0.5, 0.5),
        "reflection_delay_ui": _number(1.0, 16.0),
        "line_loss_db": _number(*LOSS_LIMITS_DB),
        "line_rate": _optional(_choice(*NRZ_RATES, *PAM4_RATES)),
        "custom_impulse": _impulse,
        "data_rate": _choice(*rates),
        "s_parameters": _s_parameters,
        "cascade": _section({
            "loss_frequency_ghz": _number(*FREQUENCY_LIMITS_GHZ),
            "termination_ohm": _number(*OHM_LIMITS),
            "parts": _parts,
        }),
    })

    def check(value, name):
        channel = section(value, name)
        stored = channel["s_parameters"]
        if stored is not None:
            try:
                s21_to_impulse(stored_s21(stored), rates[channel["data_rate"]], _SPB)
            except ValueError as error:
                raise ValueError(f"{name}.s_parameters: {error}") from None
        try:
            cascade = stored_cascade(channel["cascade"])
            calculate_cascade(cascade)
            if channel["model"] == CASCADE:
                cascade_channel(cascade, rates[channel["data_rate"]], _SPB)
        except ValueError as error:
            raise ValueError(f"{name}.cascade: {error}") from None
        return channel
    return check


_CROSSTALK_FIELDS = {
    "crosstalk": _choice(*CROSSTALK_KINDS),
    "crosstalk_strength": _number(0.0, MAX_STRENGTH),
}
_JITTER_FIELDS = {
    "jitter_rms_ui": _number(0.0, MAX_JITTER_RMS_UI),
    "jitter_dj_ui": _number(0.0, MAX_DJ_UI),
    "jitter_dcd_ui": _number(0.0, MAX_DCD_UI),
}
_CTLE_FIELDS = {
    "ctle_type": _choice(SIMPLIFIED, PCIE_REFERENCE),
    "ctle_boost": _number(0.0, 1.0),
    "ctle_adc_db": _whole_number(*ADC_LIMITS_DB),
}


_CHECK_FILE = _section({
    "format": lambda value, _: value,
    "version": lambda value, _: value,
    "active_tab": _choice("NRZ", "PAM4"),
    "tx_swing_mv": _number(*SWING_LIMITS_MV),
    "eye_limits": _section({
        rate: _section({"height_mv": _number(0.0, MAX_HEIGHT_MV), "width_ui": _number(0.0, MAX_WIDTH_UI)}) for rate in RATES
    }),
    "nrz": _section({
        "preset": _choice(CUSTOM_PRESET, *(f"Preset {p}" for p in PCIE_PRESET_DB_TABLE)),
        "mode": _choice("db", "tap", "preset"),
        "c_minus1": _number(-0.3, 0.0),
        "c_plus1": _number(-0.3, 0.0),
        "channel": _channel(NRZ_RATES),
        "noise_rms": _number(0.0, 0.2),
        **_JITTER_FIELDS,
        **_CROSSTALK_FIELDS,
        "pattern": _choice(RANDOM_PATTERN, *NRZ_PATTERNS),
        "random_bits": _digits(SYMBOL_COUNT, "01"),
        "rx_view": _choice(*RX_VIEWS),
        "sampling_phase_ui": _number(0.0, (sampling_phase_count(_SPB) - 1) / _SPB),
        **_CTLE_FIELDS,
        "dfe_taps": _dfe_taps(3),
    }),
    "pam4": _section({
        "preset": _choice(CUSTOM_PRESET, *PCIE_GEN6_PRESET_TAP_TABLE),
        "c_minus2": _number(0.0, 0.25),
        "c_minus1": _number(-0.3, 0.0),
        "c_plus1": _number(-0.25, 0.0),
        "channel": _channel(PAM4_RATES),
        "noise_rms": _number(0.0, 0.2),
        **_JITTER_FIELDS,
        **_CROSSTALK_FIELDS,
        "eye_mode": _choice(*EYE_MODES),
        "rx_view": _choice(*RX_VIEWS),
        **_CTLE_FIELDS,
        # 16 taps were added in version 9.
        "dfe_taps": _dfe_taps(3, PCIE6_TAPS),
        "symbols": _digits(SYMBOL_COUNT, "0123"),
    }),
})


def check_settings(data):
    """Return checked settings, or raise ValueError that names the first problem."""
    if type(data) is not dict or data.get("format") != FORMAT:
        raise ValueError("This is not a settings file of this program.")
    if type(data.get("version")) is not int or data["version"] < 1:
        raise ValueError("version must be a whole number from 1.")
    if data["version"] > VERSION:
        raise ValueError("The file was saved by a newer version of this program.")
    # Noise and jitter were added for NRZ in version 2 and for PAM4 in version 3.
    for section, since in (("nrz", 2), ("pam4", 3)):
        if data["version"] < since and type(data.get(section)) is dict:
            data = {**data, section: {**data[section], "noise_rms": 0.0, "jitter_rms_ui": 0.0}}
    # The PAM4 receiver EQ was added in version 4.
    if data["version"] < 4 and type(data.get("pam4")) is dict:
        receiver = {"rx_view": RX_VIEWS[0], "ctle_boost": 0.0, "dfe_taps": [0.0, 0.0, 0.0]}
        data = {**data, "pam4": {**data["pam4"], **receiver}}
    # S-parameter channels were added in version 5, four-port files in version 6, and lossy lines in version 10.
    # Version 11 added only the lossy line with a reflection, so older files need no change for it.
    # A line that is kept at other data rates was added in version 12, and one of the other tab in version 13.
    for section, rate, rates in (("nrz", "16 GT/s", NRZ_RATES), ("pam4", "64 GT/s", PAM4_RATES)):
        tab = data.get(section)
        if type(tab) is dict and type(tab.get("channel")) is dict:
            channel = dict(tab["channel"])
            if data["version"] < 5:
                channel.update(data_rate=rate, s_parameters=None)
            if data["version"] == 5:
                _upgrade_version_5(channel)
            if data["version"] < 10:
                channel["line_loss_db"] = DEFAULT_LOSS_DB
            if data["version"] < 12:
                channel["line_rate"] = None
            # The reflections of an S-parameter file were added in version 15.
            if data["version"] < 15 and type(channel.get("s_parameters")) is dict:
                channel["s_parameters"] = {**channel["s_parameters"], "reflections": None, "reference_ohm": None}
            # Cascaded parts were added in version 16.
            if data["version"] < 16:
                channel["cascade"] = _cascade_settings(default_cascade(rates))
            data = {**data, section: {**tab, "channel": channel}}
    # The PCIe reference CTLE was added in version 7, and crosstalk in version 8.
    for since, new in (
        (7, {"ctle_type": SIMPLIFIED, "ctle_adc_db": DEFAULT_ADC_DB}),
        (8, {"crosstalk": NO_CROSSTALK, "crosstalk_strength": DEFAULT_CROSSTALK}),
    ):
        for section in ("nrz", "pam4"):
            if data["version"] < since and type(data.get(section)) is dict:
                data = {**data, section: {**data[section], **new}}
    # The transmitter swing and the eye limits were added in version 14.
    if data["version"] < 14:
        limits = {rate: dict(zip(("height_mv", "width_ui"), DEFAULT_LIMITS.get(rate, NO_LIMIT))) for rate in RATES}
        data = {**data, "tx_swing_mv": DEFAULT_SWING_MV, "eye_limits": limits}
    # Deterministic jitter and duty cycle distortion were added in version 17.
    for section in ("nrz", "pam4"):
        if data["version"] < 17 and type(data.get(section)) is dict:
            data = {**data, section: {**data[section], "jitter_dj_ui": 0.0, "jitter_dcd_ui": 0.0}}
    settings = _CHECK_FILE(data, "")

    nrz, pam4 = settings["nrz"], settings["pam4"]
    for section in ("nrz", "pam4"):
        if settings[section]["ctle_type"] == PCIE_REFERENCE:
            try:
                ReferenceCtle(settings[section]["channel"]["data_rate"], settings[section]["ctle_adc_db"])
            except ValueError as error:
                raise ValueError(f"{section}.ctle_type: {error}") from None
    # The slider once reached -0.3, but the waveform was the same as at the present limit.
    nrz["c_minus1"] = max(nrz["c_minus1"], NRZ_LOWEST_CM1)
    taps = nrz["c_minus1"], nrz["c_plus1"]
    if not np.allclose(constrain_nrz_taps(*taps), taps, rtol=0.0, atol=1e-9):
        raise ValueError("The sizes of nrz.c_minus1 and nrz.c_plus1 must add up to less than 0.49.")
    if nrz["preset"] != CUSTOM_PRESET:
        _check_preset("nrz", nrz["preset"], taps, db_to_taps(*PCIE_PRESET_DB_TABLE[int(nrz["preset"].split()[-1])]))
    if pam4["preset"] != CUSTOM_PRESET:
        taps = pam4["c_minus2"], pam4["c_minus1"], pam4["c_plus1"]
        _check_preset("pam4", pam4["preset"], taps, PCIE_GEN6_PRESET_TAP_TABLE[pam4["preset"]])
    return settings


def _upgrade_version_5(channel):
    if channel.get("model") == TOUCHSTONE_V5:
        channel["model"] = TOUCHSTONE
    stored = channel.get("s_parameters")
    if type(stored) is dict and "s21_real" in stored and "s21_imag" in stored:
        curve = {"real": stored["s21_real"], "imag": stored["s21_imag"]}
        others = {key: value for key, value in stored.items() if key not in ("s21_real", "s21_imag")}
        channel["s_parameters"] = {**others, "port_pairs": None, "curves": [curve]}


def _check_preset(section, preset, taps, expected):
    if not np.allclose(taps, expected, rtol=0.0, atol=5e-5):
        raise ValueError(
            f"The taps in {section} do not belong to {preset}. "
            f'Set {section}.preset to "{CUSTOM_PRESET}" to use your own taps.'
        )


# ---------- Files ----------

def settings_text(settings):
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"


def read_settings(path):
    """Return the checked settings of a file, or raise OSError or ValueError."""
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise ValueError(f"The file is larger than {MAX_FILE_BYTES // 1_000_000} MB.")
    try:
        with open(path, encoding="utf-8-sig") as file:
            data = json.load(file)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"The file is not valid JSON: {error}") from None
    return check_settings(data)
