"""Numbers and settings as text, and what the statistical results have in common. Without an interface."""

import re

from pcie_eq.models import NrzSimulationConfig
from pcie_eq.statistical_eye import FLOOR
from pcie_eq.tx_eq import calc_levels

__all__ = [
    "NRZ_EYES", "OPENING_TIP", "PAM4_EYES", "TARGETS", "TARGET_TIP", "TIME_LABEL", "describe_ctle", "dfe_taps_text",
    "format_numbers", "format_rate", "format_rms", "no_negative_zero", "settings_rows", "target_name",
]

TARGETS = {"1e-4": 1e-4, "1e-6": 1e-6, "1e-9": 1e-9, "1e-12": 1e-12}
# Name, color, and whether the line is dashed. From the lowest eye. The outer two are often equal, so one of them is
# dashed to keep both visible.
NRZ_EYES = (("Eye", (255, 165, 0), False),)
PAM4_EYES = (("Lower", (255, 165, 0), False), ("Middle", (90, 200, 90), False), ("Upper", (80, 170, 255), True))
TIME_LABEL = "Time from Sampling Point"
TARGET_TIP = (
    "Height and width are measured where decisions are wrong at most this often.\n"
    "PCIe uses 1e-12 up to 32 GT/s, and 1e-6 at 64 GT/s, where errors are corrected afterwards."
)
OPENING_TIP = (
    "Height: range of thresholds that reach the target at the sampling point.\n"
    "Width: range of sampling times that reach it with the threshold in the middle of the eye."
)


def no_negative_zero(text):
    """Write -0.000 as 0.000. A tap that is switched off can be stored as negative zero."""
    return re.sub(r"-(?=0(\.0*)?(?![\d.]))", "", text)


def format_rms(value):
    """Write noise or jitter with three decimals like its slider, or with four if a value lies between two steps."""
    text = f"{value:.4f}"
    return text.removesuffix("0")


def format_numbers(values, digits):
    # Adding 0.0 turns -0.0 into 0.0.
    return " / ".join(f"{round(float(value), digits) + 0.0:.{digits}f}" for value in values)


def dfe_taps_text(taps):
    """Return the first three taps, and a mark if there are more. All of them would be too wide for a table."""
    return format_numbers(taps[:3], 3) + (" / ..." if len(taps) > 3 else "")


def format_rate(value):
    return f"below {FLOOR:.0e}" if value <= FLOOR else f"{value:.1e}"


def target_name(target):
    return next(name for name, value in TARGETS.items() if value == target)


def describe_ctle(config):
    reference = config.reference_ctle
    return f"Simplified, boost {config.ctle_gain:.3f}" if reference is None else f"PCIe, Adc {reference.adc_db} dB"


def settings_rows(config, units, *, preset, taps, pattern, channel, crosstalk, phase):
    """
    Return the settings of a tab as (name, value) pairs.

    taps are the transmitter taps without C0. pattern, channel and crosstalk are descriptions, and phase is the
    sampling phase in samples.
    """
    is_nrz = isinstance(config, NrzSimulationConfig)
    if is_nrz:
        cm1, cp1 = taps
        transmitter = [
            ("Preshoot / De-emphasis (dB)", format_numbers([config.pre_db, config.de_db], 2)),
            ("TX Taps (C-1 / C0 / C+1)", format_numbers([cm1, calc_levels(cm1, cp1)[0], cp1], 4)),
        ]
    else:
        cm2, cm1, cp1 = taps
        c0 = 1.0 - abs(cm2) - abs(cm1) - abs(cp1)
        transmitter = [("TX Taps (C-2 / C-1 / C0 / C+1)", format_numbers([cm2, cm1, c0, cp1], 4))]
    noise, jitter = format_rms(config.noise_rms), f"{format_rms(config.jitter_rms)} UI"
    if config.noise_rms > 0.0:
        noise += f" = {config.noise_rms * units.level_mv:.1f} mV"
    if config.jitter_rms > 0.0:
        jitter += f" = {config.jitter_rms * units.ui_ps:.3f} ps"
    bounded = [
        f"{format_rms(value)} UI" + (f" = {value * units.ui_ps:.3f} ps" if value > 0.0 else "")
        for value in (config.jitter_dj, config.jitter_dcd)
    ]
    after = "DFE" if not is_nrz and config.phase_stage == "DFE" else "CTLE"
    return [
        ("Data Rate", units.rate),
        ("Test Pattern", f"{pattern}, {len(config.symbols)} symbols"),
        ("TX Swing", f"{units.swing_mv:g} mV peak to peak"),
        ("TX Preset", preset),
        *transmitter,
        ("Channel", channel),
        ("RX Noise (RMS)", noise),
        ("TX Jitter (RMS)", jitter),
        ("TX DJ / DCD (Peak to Peak)", " / ".join(bounded)),
        ("Crosstalk", crosstalk),
        ("CTLE", describe_ctle(config)),
        ("DFE Taps", format_numbers(config.dfe_taps, 3)),
        ("Sampling Phase", f"{format_numbers([phase / config.spb], 3)} UI" + (
            "" if is_nrz else f", chosen automatically after the {after}"
        )),
    ]
