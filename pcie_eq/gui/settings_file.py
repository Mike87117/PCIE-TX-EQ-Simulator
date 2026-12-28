"""
Save the window's settings to a JSON file and load them again.

A file is checked completely before anything in the window changes. pcie_eq/settings_format.py has its format.
"""

import os

import numpy as np
from PyQt5.QtCore import QIODevice, QSaveFile
from PyQt5.QtWidgets import QFileDialog, QMessageBox

from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.report_export import on_export_report
from pcie_eq.help_texts import FILE_TIPS
from pcie_eq.settings_format import (
    FILE_NAME, FORMAT, VERSION, channel_settings, check_settings, pam4_from_digits, pam4_to_digits,
    read_settings, settings_text,
)
from pcie_eq.tx_eq import calc_levels

__all__ = ["SettingsFileMixin", "build_file_menu", "collect_settings", "check_settings", "apply_settings"]

FILE_FILTER = "Settings (*.json);;All files (*)"
_CROSSTALK_FIELDS = "crosstalk", "crosstalk_strength"


# ---------- Window state ----------

def collect_settings(window):
    """Return the current settings of both tabs as JSON-ready values."""
    return {
        "format": FORMAT,
        "version": VERSION,
        "active_tab": "PAM4" if window.tabs.currentWidget() is window.pam4_tab else "NRZ",
        **window.units.settings(),
        "nrz": {
            "preset": window.current_preset,
            "mode": window.control_mode,
            "c_minus1": window.cm1_current,
            "c_plus1": window.cp1_current,
            "channel": {"lowpass_alpha": window.channel_alpha_current, **channel_settings(window.channel_menu)},
            "noise_rms": window.noise_rms_current,
            "jitter_rms_ui": window.jitter_rms_current,
            "jitter_dj_ui": window.jitter_dj_current,
            "jitter_dcd_ui": window.jitter_dcd_current,
            **dict(zip(_CROSSTALK_FIELDS, window.crosstalk_menu.state())),
            "pattern": window.pattern_combo.currentText(),
            "random_bits": "".join(map(str, window.random_bits.tolist())),
            "rx_view": window.rx_view_mode,
            "sampling_phase_ui": window.sampling_phase_current / SPB,
            "ctle_type": window.ctle_menu.state()[0],
            "ctle_boost": window.ctle_boost_current,
            "ctle_adc_db": window.ctle_menu.adc_db,
            "dfe_taps": [window.dfe_tap1_current, window.dfe_tap2_current, window.dfe_tap3_current],
        },
        "pam4": {
            "preset": window.gen6_preset_current,
            "c_minus2": window.pam4_cm2_current,
            "c_minus1": window.pam4_cm1_current,
            "c_plus1": window.pam4_cp1_current,
            "channel": {"lowpass_alpha": window.pam4_alpha_current, **channel_settings(window.pam4_channel_menu)},
            "noise_rms": window.pam4_noise_rms_current,
            "jitter_rms_ui": window.pam4_jitter_rms_current,
            "jitter_dj_ui": window.pam4_jitter_dj_current,
            "jitter_dcd_ui": window.pam4_jitter_dcd_current,
            **dict(zip(_CROSSTALK_FIELDS, window.pam4_crosstalk_menu.state())),
            "eye_mode": window.pam4_eye_mode,
            "rx_view": window.pam4_rx_view_mode,
            "ctle_type": window.pam4_ctle_menu.state()[0],
            "ctle_boost": window.pam4_ctle_boost_current,
            "ctle_adc_db": window.pam4_ctle_menu.adc_db,
            "dfe_taps": list(window.pam4_dfe_taps_current),
            "symbols": pam4_to_digits(window.pam4_symbols),
        },
    }


def apply_settings(window, settings):
    """Put checked settings into the window and redraw both tabs."""
    nrz, pam4 = settings["nrz"], settings["pam4"]
    with window.ui_sync() as active:
        if not active:
            return
        window.units.restore(settings)
        window.current_preset = nrz["preset"]
        window.control_mode = nrz["mode"]
        window.cm1_current, window.cp1_current = nrz["c_minus1"], nrz["c_plus1"]
        pre_db, de_db = calc_levels(window.cm1_current, window.cp1_current)[4:]
        window.pre_db_current = float(np.clip(pre_db, 0.0, 6.0))
        window.de_db_current = float(np.clip(de_db, -12.0, 0.0))
        window.channel_alpha_current = nrz["channel"]["lowpass_alpha"]
        window.noise_rms_current = nrz["noise_rms"]
        window.jitter_rms_current = nrz["jitter_rms_ui"]
        window.jitter_dj_current, window.jitter_dcd_current = nrz["jitter_dj_ui"], nrz["jitter_dcd_ui"]
        window.crosstalk_menu.restore_state((nrz["crosstalk"], nrz["crosstalk_strength"]))
        window.channel_menu.restore(nrz["channel"])
        window.random_bits = np.array(list(map(int, nrz["random_bits"])), dtype=window.random_bits.dtype)
        window.select_nrz_pattern(nrz["pattern"])
        window.rx_view_mode = nrz["rx_view"]
        window.sampling_phase_current = round(nrz["sampling_phase_ui"] * SPB)
        window.ctle_boost_current = nrz["ctle_boost"]
        window.ctle_menu.restore_state((nrz["ctle_type"], nrz["ctle_adc_db"]))
        window.dfe_tap1_current, window.dfe_tap2_current, window.dfe_tap3_current = nrz["dfe_taps"]

        window.gen6_preset_current = pam4["preset"]
        window.pam4_cm2_current = pam4["c_minus2"]
        window.pam4_cm1_current = pam4["c_minus1"]
        window.pam4_cp1_current = pam4["c_plus1"]
        window.pam4_alpha_current = pam4["channel"]["lowpass_alpha"]
        window.pam4_noise_rms_current = pam4["noise_rms"]
        window.pam4_jitter_rms_current = pam4["jitter_rms_ui"]
        window.pam4_jitter_dj_current, window.pam4_jitter_dcd_current = pam4["jitter_dj_ui"], pam4["jitter_dcd_ui"]
        window.pam4_crosstalk_menu.restore_state((pam4["crosstalk"], pam4["crosstalk_strength"]))
        window.pam4_channel_menu.restore(pam4["channel"])
        window.pam4_eye_mode = pam4["eye_mode"]
        window.pam4_rx_view_mode = pam4["rx_view"]
        window.pam4_ctle_boost_current = pam4["ctle_boost"]
        window.pam4_ctle_menu.restore_state((pam4["ctle_type"], pam4["ctle_adc_db"]))
        window.pam4_dfe_taps_current = pam4["dfe_taps"]
        for hint in window.auto_hints:
            hint.forget()
        window.pam4_symbols = pam4_from_digits(pam4["symbols"])
        window.tabs.setCurrentWidget(window.pam4_tab if settings["active_tab"] == "PAM4" else window.nrz_tab)
    window.units.redraw()


# ---------- File menu ----------

def write_safely(path, text):
    """Write a text file, or raise OSError. An existing file is replaced only after everything is written."""
    file, data = QSaveFile(os.fspath(path)), text.encode("utf-8")
    if not file.open(QIODevice.WriteOnly) or file.write(data) != len(data) or not file.commit():
        raise OSError(file.errorString())


def ask_to_save(window):
    """Ask what to do with unsaved changes. Returns QMessageBox.Save, Discard or Cancel."""
    return QMessageBox.question(
        window, "Unsaved Changes", "The settings have changed since they were last saved.\n\nSave them before closing?",
        QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save,
    )


def build_file_menu(window):
    menu = window.menuBar().addMenu("&File")
    menu.setToolTipsVisible(True)
    window.action_open_settings = menu.addAction("&Open Settings...", window.on_open_settings, "Ctrl+O")
    window.action_save_settings = menu.addAction("&Save Settings...", window.on_save_settings, "Ctrl+S")
    menu.addSeparator()
    window.action_export_report = menu.addAction("&Export Report...", lambda: on_export_report(window), "Ctrl+R")
    for name, action in zip(FILE_TIPS, (window.action_open_settings, window.action_save_settings, window.action_export_report)):
        set_tip(action, FILE_TIPS[name])


class SettingsFileMixin:
    """File menu actions for PCIeTxEqSimulator."""

    def finish_editing(self):
        """Apply text still being typed. Otherwise a focused box would keep it and overwrite loaded settings."""
        if self.focusWidget() is not None:
            self.focusWidget().clearFocus()

    def save_settings(self, path):
        self.finish_editing()
        write_safely(path, settings_text(collect_settings(self)))
        self.undo_history.mark_saved()

    def load_settings(self, path):
        """Load a settings file. On failure nothing changes and OSError or ValueError is raised."""
        settings = read_settings(path)
        self.finish_editing()
        apply_settings(self, settings)
        self.undo_history.mark_saved()

    def confirm_close(self):
        """Offer to save changed settings. Returns False if the window must stay open."""
        self.finish_editing()
        if not self.undo_history.has_unsaved_changes():
            return True
        answer = ask_to_save(self)
        return self.on_save_settings() if answer == QMessageBox.Save else answer == QMessageBox.Discard

    def on_save_settings(self):
        """Returns whether the settings were saved."""
        path, _ = QFileDialog.getSaveFileName(self, "Save Settings", FILE_NAME, FILE_FILTER)
        if not path:
            return False
        try:
            self.save_settings(path)
        except OSError as error:
            QMessageBox.warning(self, "Save Settings", f"Could not save {os.path.basename(path)}.\n\n{error}")
            return False
        return True

    def on_open_settings(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Settings", "", FILE_FILTER)
        if not path:
            return
        try:
            self.load_settings(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(
                self, "Open Settings", f"Could not open {os.path.basename(path)}. Nothing was changed.\n\n{error}"
            )
