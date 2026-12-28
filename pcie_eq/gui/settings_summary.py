"""The settings of one tab as text."""

from pcie_eq import result_texts

__all__ = ["settings_rows"]


def settings_rows(window, is_pam4, config):
    """Return (name, value) pairs. config must be made from the current settings of the window."""
    if is_pam4:
        channel_menu, crosstalk_menu = window.pam4_channel_menu, window.pam4_crosstalk_menu
        others = {
            "preset": window.gen6_preset_current, "taps": (config.cm2, config.cm1, config.cp1), "pattern": "Random PAM4",
            "phase": window.pam4_t_center_phase,
        }
    else:
        channel_menu, crosstalk_menu = window.channel_menu, window.crosstalk_menu
        others = {
            "preset": window.current_preset, "taps": (window.cm1_current, window.cp1_current),
            "pattern": window.pattern_combo.currentText(), "phase": config.sampling_phase,
        }
    return result_texts.settings_rows(
        config, window.units.for_tab(is_pam4), channel=channel_menu.full_description(config.channel_alpha),
        crosstalk=crosstalk_menu.describe(), **others,
    )
