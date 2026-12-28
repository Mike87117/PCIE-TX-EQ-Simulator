"""The settings of one tab as text."""

from pcie_eq.gui.constants import SPB
from pcie_eq.gui.preset_table import format_numbers
from pcie_eq.gui.value_edit import format_rms
from pcie_eq.tx_eq import calc_levels

__all__ = ["settings_rows"]


def settings_rows(window, is_pam4, config):
    """Return (name, value) pairs. config must be made from the current settings of the window."""
    if is_pam4:
        crosstalk_menu = window.pam4_crosstalk_menu
        channel_menu, ctle_menu, preset = window.pam4_channel_menu, window.pam4_ctle_menu, window.gen6_preset_current
        c0 = 1.0 - abs(config.cm2) - abs(config.cm1) - abs(config.cp1)
        transmitter = [
            ("TX Taps (C-2 / C-1 / C0 / C+1)", format_numbers([config.cm2, config.cm1, c0, config.cp1], 4)),
        ]
        pattern, phase = "Random PAM4", window.pam4_t_center_phase
    else:
        crosstalk_menu = window.crosstalk_menu
        channel_menu, ctle_menu, preset = window.channel_menu, window.ctle_menu, window.current_preset
        c0 = calc_levels(window.cm1_current, window.cp1_current)[0]
        transmitter = [
            ("Preshoot / De-emphasis (dB)", format_numbers([config.pre_db, config.de_db], 2)),
            ("TX Taps (C-1 / C0 / C+1)", format_numbers([window.cm1_current, c0, window.cp1_current], 4)),
        ]
        pattern, phase = window.pattern_combo.currentText(), config.sampling_phase
    boost, units = config.ctle_gain, window.units.for_tab(is_pam4)
    noise, jitter = format_rms(config.noise_rms), f"{format_rms(config.jitter_rms)} UI"
    if config.noise_rms > 0.0:
        noise += f" = {config.noise_rms * units.level_mv:.1f} mV"
    if config.jitter_rms > 0.0:
        jitter += f" = {config.jitter_rms * units.ui_ps:.3f} ps"
    bounded = [
        f"{format_rms(value)} UI" + (f" = {value * units.ui_ps:.3f} ps" if value > 0.0 else "")
        for value in (config.jitter_dj, config.jitter_dcd)
    ]
    after = "DFE" if is_pam4 and config.phase_stage == "DFE" else "CTLE"
    return [
        ("Data Rate", channel_menu.rate),
        ("Test Pattern", f"{pattern}, {len(config.symbols)} symbols"),
        ("TX Swing", f"{units.swing_mv:g} mV peak to peak"),
        ("TX Preset", preset),
        *transmitter,
        ("Channel", channel_menu.full_description(config.channel_alpha)),
        ("RX Noise (RMS)", noise),
        ("TX Jitter (RMS)", jitter),
        ("TX DJ / DCD (Peak to Peak)", " / ".join(bounded)),
        ("Crosstalk", crosstalk_menu.describe()),
        ("CTLE", ctle_menu.describe(boost) if ctle_menu.is_reference else f"Simplified, boost {boost:.3f}"),
        ("DFE Taps", format_numbers(config.dfe_taps, 3)),
        ("Sampling Phase", f"{format_numbers([phase / SPB], 3)} UI" + (f", chosen automatically after the {after}" if is_pam4 else "")),
    ]
