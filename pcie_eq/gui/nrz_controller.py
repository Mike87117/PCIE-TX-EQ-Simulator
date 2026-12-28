"""
NRZ Controller Mixin for PCIe TX/RX EQ Simulator.

Contains NRZ-specific UI synchronization, handlers, simulation orchestration,
plotting, and status rendering methods.
"""

import numpy as np
from PyQt5.QtWidgets import QMessageBox
import pyqtgraph as pg

from pcie_eq.tx_eq import (
    NRZ_LOWEST_CM1,
    PCIE_PRESET_DB_TABLE,
    db_to_taps,
    resolve_nrz_preset,
    calc_levels,
)
from pcie_eq.auto_tune import auto_dfe_taps, auto_receiver
from pcie_eq.eq_search import auto_ctle
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI
from pcie_eq.cursors import apply_dfe_to_cursors, measure_cursors, nrz_tx_taps
from pcie_eq.metrics import calculate_eye_metrics
from pcie_eq.models import NrzSimulationConfig
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, sampling_phase_count, select_phase_centered_trace_starts
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_nrz_presets, statistical_config
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.patterns import generate_random_nrz_bits
from pcie_eq.gui.constants import (
    BIT_COUNT,
    SPB,
    PLOT_BITS,
    EYE_UI,
    MAX_EYE_TRACES,
    REALTIME_EYE_TRACES,
    REALTIME_EYE_INTERVAL_MS,
)
from pcie_eq.gui.ctle_menu import PCIE_REFERENCE
from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.help_texts import EYE_TIP, NRZ_STATUS_TIPS
from pcie_eq.gui.nrz_patterns import MENU_PATTERNS, RANDOM_PATTERN, generate_nrz_pattern_bits
from pcie_eq.gui.tab_layout import set_eye_title
from pcie_eq.gui.value_edit import format_rms

__all__ = ["NrzControllerMixin"]

CTLE_ALPHA = 0.08


class NrzControllerMixin:
    """
    Mixin providing NRZ tab UI synchronization, handlers, simulation pipeline
    orchestration, plotting, and info panel rendering for PCIeTxEqSimulator.
    """

    def set_preset_combo_silent(self, text):
        self.preset_combo.blockSignals(True)
        try:
            idx = self.preset_combo.findText(text)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
        finally:
            self.preset_combo.blockSignals(False)

    def sync_ui_from_state(self, update_edits=True):
        self.set_slider_value_silent(self.slider_cm1["slider"], round(self.cm1_current * 1000))
        self.set_slider_value_silent(self.slider_cp1["slider"], round(self.cp1_current * 1000))
        self.set_slider_value_silent(self.slider_alpha["slider"], round(self.channel_alpha_current * 1000))
        self.set_slider_value_silent(self.slider_noise["slider"], round(self.noise_rms_current * 1000))
        self.set_slider_value_silent(self.slider_jitter["slider"], round(self.jitter_rms_current * 1000))
        self.set_slider_value_silent(self.slider_dj["slider"], round(self.jitter_dj_current * 1000))
        self.set_slider_value_silent(self.slider_dcd["slider"], round(self.jitter_dcd_current * 1000))
        self.set_preset_combo_silent(self.current_preset)

        # RX UI Sync
        self.set_slider_value_silent(self.slider_phase["slider"], self.sampling_phase_current)
        self.set_slider_value_silent(self.slider_ctle["slider"], round(self.ctle_boost_current * 1000))
        self.ctle_menu.sync()
        self.set_slider_value_silent(self.slider_dfe1["slider"], round(self.dfe_tap1_current * 1000))
        self.set_slider_value_silent(self.slider_dfe2["slider"], round(self.dfe_tap2_current * 1000))
        self.set_slider_value_silent(self.slider_dfe3["slider"], round(self.dfe_tap3_current * 1000))
        self.rx_view_combo.blockSignals(True)
        idx = self.rx_view_combo.findText(self.rx_view_mode)
        if idx >= 0:
            self.rx_view_combo.setCurrentIndex(idx)
        self.rx_view_combo.blockSignals(False)

        if not update_edits:
            return

        edit_rows = [
            (self.slider_cm1["edit"], f"{self.cm1_current:.4f}"),
            (self.slider_cp1["edit"], f"{self.cp1_current:.4f}"),
            (self.slider_alpha["edit"], f"{self.channel_alpha_current:.3f}"),
            (self.slider_noise["edit"], format_rms(self.noise_rms_current)),
            (self.slider_jitter["edit"], format_rms(self.jitter_rms_current)),
            (self.slider_dj["edit"], format_rms(self.jitter_dj_current)),
            (self.slider_dcd["edit"], format_rms(self.jitter_dcd_current)),
            (self.slider_phase["edit"], f"{self.sampling_phase_current / SPB:.3f}"),
            (self.slider_ctle["edit"], f"{self.ctle_boost_current:.3f}"),
            (self.slider_dfe1["edit"], f"{self.dfe_tap1_current:.3f}"),
            (self.slider_dfe2["edit"], f"{self.dfe_tap2_current:.3f}"),
            (self.slider_dfe3["edit"], f"{self.dfe_tap3_current:.3f}"),
        ]
        for edit, text in edit_rows:
            if not edit.is_being_typed():
                self.set_edit_text_silent(edit, text)

    def enforce_tap_constraint(self, cm1, cp1):
        cm1 = float(np.clip(-abs(cm1), NRZ_LOWEST_CM1, 0.0))
        cp1 = float(np.clip(-abs(cp1), -0.3, 0.0))
        if abs(cm1) + abs(cp1) >= 0.49:
            scale = 0.49 / (abs(cm1) + abs(cp1))
            cm1 *= scale
            cp1 *= scale
        return cm1, cp1

    def set_custom_preset(self):
        self.current_preset = "Custom"

    def apply_preset(self, preset_id):
        self.cm1_current, self.cp1_current, self.pre_db_current, self.de_db_current = (
            resolve_nrz_preset(preset_id)
        )
        self.control_mode = "preset"
        self.current_preset = f"Preset {preset_id}"

    def use_taps(self, cm1, cp1):
        self.control_mode = "tap"
        self.set_custom_preset()
        self.cm1_current, self.cp1_current = self.enforce_tap_constraint(cm1, cp1)
        _, _, _, _, pre_db, de_db = calc_levels(self.cm1_current, self.cp1_current)
        self.pre_db_current = float(np.clip(pre_db, 0.0, 6.0))
        self.de_db_current = float(np.clip(de_db, -12.0, 0.0))

    def nrz_rx_stage(self):
        """The stage selected in the RX view menu, as named in preset_compare."""
        return next((stage for stage in ("CTLE", "DFE") if stage in self.rx_view_mode), "Channel")

    def compare_presets_now(self):
        stage = self.nrz_rx_stage()
        return stage, compare_nrz_presets(self.nrz_config(), stage)

    def is_found_eq_in_use(self, result):
        config = self.nrz_config()
        return statistical_config(config, result.stage, config.sampling_phase) == result.config

    def apply_found_eq(self, result):
        """Use a preset and a CTLE setting from the search, and show the DFE stage they were found for."""
        self.apply_compared_preset(result, with_ctle=True)

    def apply_found_rate(self, result, rate, line):
        """Use a line at a data rate, with the noise, the jitter and the equalization that belong to it."""
        with self.ui_sync() as active:
            if not active:
                return
            message = self.channel_menu.use_line(line, rate)
            self.ctle_menu.restore_state((PCIE_REFERENCE, result.config.reference_ctle.adc_db))
            self.noise_rms_current, self.jitter_rms_current = result.config.noise_rms, result.config.jitter_rms
            self.jitter_dj_current, self.jitter_dcd_current = result.config.jitter_dj, result.config.jitter_dcd
        self.apply_found_eq(result)
        self.tabs.setCurrentWidget(self.nrz_tab)
        if message:
            QMessageBox.warning(self, "S-parameters", message)

    def apply_compared_preset(self, result, with_ctle=False):
        """Use a compared preset together with the receiver settings it was measured with."""
        with self.ui_sync() as active:
            if not active:
                return
            self.undo_history.begin_step()
            if with_ctle:
                if result.config.reference_ctle is None:
                    self.ctle_boost_current = result.config.ctle_gain
                else:
                    self.ctle_menu.set_adc(result.config.reference_ctle.adc_db)
                self.rx_view_mode = "DFE (Sample Margin)"
            self.apply_preset(result.preset)
            self.use_auto_receiver(result)
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def use_auto_receiver(self, result):
        """Use the automatic sampling phase and, if there are any, the automatic DFE taps of a result."""
        self.sampling_phase_current = result.phase
        self.phase_hint.remember()
        if result.dfe_taps is not None:
            self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current = result.dfe_taps
            self.dfe_hint.remember()

    def apply_mapped_taps(self, measured):
        """Use a cell or a preset of the tap map together with the receiver settings it was measured with."""
        with self.ui_sync() as active:
            if not active:
                return
            self.undo_history.begin_step()
            if measured.preset is None:
                self.use_taps(measured.cm1, measured.cp1)
            else:
                self.apply_preset(measured.preset)
            self.use_auto_receiver(measured)
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def preset_target_if_clipped(self):
        """Return the preset's (pre_db, de_db) target if tap limits prevent reaching it, else None."""
        if not self.current_preset.startswith("Preset "):
            return None
        target = PCIE_PRESET_DB_TABLE[int(self.current_preset.split()[-1])]
        if np.allclose(target, (self.pre_db_current, self.de_db_current), rtol=0.0, atol=0.005):
            return None
        return target

    def on_preset_change(self, _index):
        if self.syncing_ui:
            return

        text = self.preset_combo.currentText()
        with self.ui_sync() as active:
            if not active:
                return
            if text == "Custom":
                self.current_preset = "Custom"
                self.sync_ui_from_state(update_edits=True)
                self.redraw_all()
                return
            if text.startswith("Preset "):
                preset_id = int(text.split()[-1])
                self.apply_preset(preset_id)
                self.sync_ui_from_state(update_edits=True)
                self.redraw_all()

    def on_edit_change(self, target):
        if self.syncing_ui:
            return

        with self.ui_sync() as active:
            if not active:
                return
            try:
                if target == "cm1":
                    self.control_mode = "tap"
                    self.set_custom_preset()
                    cm1 = float(self.slider_cm1["edit"].text())
                    self.cm1_current, self.cp1_current = self.enforce_tap_constraint(
                        cm1, self.cp1_current
                    )
                    _, _, _, _, pre_db, de_db = calc_levels(self.cm1_current, self.cp1_current)
                    self.pre_db_current = float(np.clip(pre_db, 0.0, 6.0))
                    self.de_db_current = float(np.clip(de_db, -12.0, 0.0))
                elif target == "cp1":
                    self.control_mode = "tap"
                    self.set_custom_preset()
                    cp1 = float(self.slider_cp1["edit"].text())
                    self.cm1_current, self.cp1_current = self.enforce_tap_constraint(
                        self.cm1_current, cp1
                    )
                    _, _, _, _, pre_db, de_db = calc_levels(self.cm1_current, self.cp1_current)
                    self.pre_db_current = float(np.clip(pre_db, 0.0, 6.0))
                    self.de_db_current = float(np.clip(de_db, -12.0, 0.0))
                elif target == "alpha":
                    alpha = float(self.slider_alpha["edit"].text())
                    self.channel_alpha_current = float(np.clip(alpha, 0.001, 0.3))
                elif target == "noise":
                    self.noise_rms_current = float(np.clip(float(self.slider_noise["edit"].text()), 0.0, 0.2))
                elif target == "jitter":
                    self.jitter_rms_current = float(np.clip(float(self.slider_jitter["edit"].text()), 0.0, 0.1))
                elif target == "dj":
                    self.jitter_dj_current = float(np.clip(float(self.slider_dj["edit"].text()), 0.0, MAX_DJ_UI))
                elif target == "dcd":
                    self.jitter_dcd_current = float(np.clip(float(self.slider_dcd["edit"].text()), 0.0, MAX_DCD_UI))
            except ValueError:
                self.sync_ui_from_state(update_edits=True)
                return

            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()
            if target in ("cm1", "cp1"):
                self.explain_tap_limit(target, cm1 if target == "cm1" else cp1)

    def explain_tap_limit(self, target, typed):
        """Say why the box does not show the number that was typed."""
        used = self.cm1_current if target == "cm1" else self.cp1_current
        if abs(abs(typed) - abs(used)) < 5e-5:
            return
        row = self.slider_cm1 if target == "cm1" else self.slider_cp1
        row["edit"].explain(
            "The sizes of C-1 and C+1 add up to at most 0.49, so both were reduced:\n"
            f"C-1 is {self.cm1_current:.4f}, and C+1 is {self.cp1_current:.4f}."
        )

    def on_tap_slider_change(self):
        if self.syncing_ui:
            return

        with self.ui_sync() as active:
            if not active:
                return
            self.use_taps(
                self.slider_value(self.slider_cm1, self.cm1_current), self.slider_value(self.slider_cp1, self.cp1_current)
            )
            self.sync_ui_from_state(update_edits=True)
            if self.is_any_slider_down():
                self.update_nrz_realtime()
            else:
                self.redraw_all()

    def on_alpha_slider_change(self):
        if self.syncing_ui:
            return

        with self.ui_sync() as active:
            if not active:
                return
            self.channel_alpha_current = self.slider_alpha["slider"].value() / 1000
            self.sync_ui_from_state(update_edits=True)
            if self.is_any_slider_down():
                self.update_nrz_realtime()
            else:
                self.redraw_all()

    def on_impairment_slider_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.noise_rms_current = self.slider_value(self.slider_noise, self.noise_rms_current)
            self.jitter_rms_current = self.slider_value(self.slider_jitter, self.jitter_rms_current)
            self.jitter_dj_current = self.slider_value(self.slider_dj, self.jitter_dj_current)
            self.jitter_dcd_current = self.slider_value(self.slider_dcd, self.jitter_dcd_current)
            self.sync_ui_from_state(update_edits=True)
            if self.is_any_slider_down():
                self.update_nrz_realtime()
            else:
                self.redraw_all()

    def on_channel_menu_change(self):
        """Also for the crosstalk menu."""
        with self.ui_sync() as active:
            if not active:
                return
            self.ctle_menu.sync()  # The data rate may have changed.
            if self.is_any_slider_down():
                self.update_nrz_realtime()
            else:
                self.redraw_all()

    def is_any_slider_down(self):
        menus = self.channel_menu, self.ctle_menu, self.crosstalk_menu
        return any(menu.is_slider_down() for menu in menus) or any(
            s["slider"].isSliderDown()
            for s in (
                self.slider_cm1, self.slider_cp1, self.slider_alpha, self.slider_noise, self.slider_jitter,
                self.slider_dj, self.slider_dcd,
                self.slider_phase, self.slider_ctle, self.slider_dfe1, self.slider_dfe2, self.slider_dfe3
            )
        )

    def on_slider_released(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def nrz_rx_values(self):
        return self.ctle_boost_current, self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current

    def show_changed_rx_stage(self, before):
        """Switch to the first view that shows what was changed. Otherwise the plots would not react."""
        after = self.nrz_rx_values()
        if after[1:] != before[1:]:
            self.rx_view_mode = "DFE (Sample Margin)"
        elif after != before and self.nrz_rx_stage() == "Channel":
            self.rx_view_mode = "CTLE"

    def on_rx_slider_change(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            before = self.nrz_rx_values()
            self.sampling_phase_current = self.slider_phase["slider"].value()
            rows = (self.slider_ctle, self.slider_dfe1, self.slider_dfe2, self.slider_dfe3)
            self.ctle_boost_current, self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current = map(
                self.slider_value, rows, before
            )
            self.show_changed_rx_stage(before)
            self.sync_ui_from_state(update_edits=True)
            if self.is_any_slider_down():
                self.update_nrz_realtime()
            else:
                self.redraw_all()

    def on_rx_edit_change(self, target):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            before = self.nrz_rx_values()
            try:
                if target == "phase":
                    val = float(self.slider_phase["edit"].text())
                    self.sampling_phase_current = int(np.clip(round(val * SPB), 0, sampling_phase_count(SPB) - 1))
                elif target == "ctle":
                    val = float(self.slider_ctle["edit"].text())
                    self.ctle_boost_current = float(np.clip(val, 0.0, 1.0))
                elif target == "dfe1":
                    val = float(self.slider_dfe1["edit"].text())
                    self.dfe_tap1_current = float(np.clip(val, -0.5, 0.5))
                elif target == "dfe2":
                    val = float(self.slider_dfe2["edit"].text())
                    self.dfe_tap2_current = float(np.clip(val, -0.5, 0.5))
                elif target == "dfe3":
                    val = float(self.slider_dfe3["edit"].text())
                    self.dfe_tap3_current = float(np.clip(val, -0.5, 0.5))
            except ValueError:
                self.sync_ui_from_state(update_edits=True)
                return
            self.show_changed_rx_stage(before)
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_ctle_menu_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            if self.nrz_rx_stage() == "Channel":
                self.rx_view_mode = "CTLE"
            self.sync_ui_from_state(update_edits=True)
            if self.is_any_slider_down():
                self.update_nrz_realtime()
            else:
                self.redraw_all()

    def on_rx_view_change(self):
        if self.syncing_ui:
            return
        self.rx_view_mode = self.rx_view_combo.currentText()
        self.redraw_all()

    def on_reset_rx(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.sampling_phase_current = SPB // 2
            self.ctle_boost_current = 0.0
            self.ctle_menu.reset()
            self.dfe_tap1_current = 0.0
            self.dfe_tap2_current = 0.0
            self.dfe_tap3_current = 0.0
            self.phase_hint.forget()
            self.dfe_hint.forget()
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def nrz_ctle(self, wave):
        """Apply the CTLE that is in use to a waveform."""
        return apply_ctle(wave, self.ctle_boost_current, CTLE_ALPHA, self.ctle_menu.reference(), SPB)

    def nrz_cursor_stages(self, response):
        """Cursors at the current sampling phase after the channel, the CTLE, and the DFE."""
        taps = nrz_tx_taps(self.pre_db_current, self.de_db_current)
        after_ctle = measure_cursors(
            response, taps, self.sampling_phase_current, SPB, self.ctle_boost_current, CTLE_ALPHA,
            self.ctle_menu.reference(),
        )
        dfe_taps = [self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current]
        return {
            "Channel": measure_cursors(response, taps, self.sampling_phase_current, SPB),
            "CTLE": after_ctle,
            "DFE": apply_dfe_to_cursors(after_ctle, dfe_taps),
        }

    def on_auto_phase(self):
        with self.ui_sync() as active:
            if not active:
                return
            stage = self.nrz_rx_stage()
            tuned = auto_receiver(self.nrz_config(), stage)
            self.sampling_phase_current = tuned.sampling_phase
            self.phase_hint.remember()
            if stage == "DFE":
                # The taps belong to a phase, and this phase was chosen for its best taps.
                self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current = tuned.dfe_taps
                self.dfe_hint.remember()
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_auto_dfe(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current = (
                auto_dfe_taps(self.nrz_config())
            )
            self.dfe_hint.remember()
            self.rx_view_mode = "DFE (Sample Margin)"
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_auto_ctle(self):
        with self.ui_sync() as active:
            if not active:
                return
            stage = "DFE" if self.nrz_rx_stage() == "DFE" else "CTLE"
            with self.wait_cursor():
                tuned = auto_ctle(self.nrz_config(), stage, DEFAULT_TARGET["NRZ"])
            self.ctle_menu.set_adc(tuned.reference_ctle.adc_db)
            self.sampling_phase_current = tuned.sampling_phase
            self.phase_hint.remember()
            if stage == "DFE":
                self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current = tuned.dfe_taps
                self.dfe_hint.remember()
            else:
                self.rx_view_mode = "CTLE"
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_generate_new_waveform(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.random_bits = generate_random_nrz_bits(BIT_COUNT, rng=self.pattern_rng)
            self.select_nrz_pattern(RANDOM_PATTERN)
            self.redraw_all()

    def select_nrz_pattern(self, name):
        """
        Load a pattern without redrawing. Random restores the last random bits.

        A pattern that only a settings file contains is in the menu as long as it is used.
        """
        if self.pattern_combo.findText(name) < 0:
            self.pattern_combo.addItem(name)
        self.pattern_combo.setCurrentText(name)
        for index in reversed(range(len(MENU_PATTERNS), self.pattern_combo.count())):
            if index != self.pattern_combo.currentIndex():
                self.pattern_combo.removeItem(index)
        is_random = name == RANDOM_PATTERN
        self.btn_new_wave.setEnabled(is_random)
        bits = self.random_bits if is_random else generate_nrz_pattern_bits(name)
        self.bits = bits.astype(self.random_bits.dtype)
        self.symbols = 2 * self.bits - 1

    def on_nrz_pattern_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.select_nrz_pattern(self.pattern_combo.currentText())
            self.redraw_all()

    def on_reset_no_eq(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.pre_db_current = 0.0
            self.de_db_current = 0.0
            self.cm1_current, self.cp1_current = db_to_taps(
                self.pre_db_current, self.de_db_current
            )
            self.current_preset = "Preset 4"
            self.control_mode = "preset"
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_reset_channel(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.channel_alpha_current = 0.08
            self.noise_rms_current = 0.0
            self.jitter_rms_current = self.jitter_dj_current = self.jitter_dcd_current = 0.0
            self.crosstalk_menu.reset()
            self.channel_menu.reset()
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_reset_all(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.pre_db_current = 0.0
            self.de_db_current = 0.0
            self.cm1_current, self.cp1_current = db_to_taps(
                self.pre_db_current, self.de_db_current
            )
            self.current_preset = "Preset 4"
            self.control_mode = "preset"
            self.channel_alpha_current = 0.08
            self.noise_rms_current = 0.0
            self.jitter_rms_current = self.jitter_dj_current = self.jitter_dcd_current = 0.0
            self.crosstalk_menu.reset()
            self.channel_menu.reset()

            # Reset RX EQ too
            self.sampling_phase_current = SPB // 2
            self.ctle_boost_current = 0.0
            self.ctle_menu.reset()
            self.dfe_tap1_current = 0.0
            self.dfe_tap2_current = 0.0
            self.dfe_tap3_current = 0.0
            self.phase_hint.forget()
            self.dfe_hint.forget()
            self.rx_view_mode = "Channel (Before RX EQ)"
            self.select_nrz_pattern(RANDOM_PATTERN)

            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def on_toggle_nrz_detail(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("NRZ TX/RX EQ Details")
        msg.setIcon(QMessageBox.Information)
        msg.setText(translate("Teaching Simulator Detailed Information"))
        msg.setInformativeText(translate(
            "Teaching Focus:\n"
            "- NRZ waveform uses a measurement-like Va/Vb/Vc level model.\n"
            "- User directly controls C-1 and C+1.\n"
            "- C-1 controls Preshoot and raises Vc relative to Vb. It ends at 6 dB of Preshoot.\n"
            "- C+1 controls De-emphasis and lowers Vb relative to Va.\n"
            "- Preshoot dB and De-emphasis dB are displayed as derived measurement values, not direct UI controls.\n"
            "- Va is the first bit after transition.\n"
            "- Vb is the repeated / de-emphasized level.\n"
            "- Vc is the last bit before transition / preshoot level.\n"
            "- tx_fir() is kept only as an ideal FIR reference, not as the default NRZ waveform display.\n"
            "- This is a teaching simulator, not a PCIe compliance calculator.\n\n"
            "Channel & RX EQ:\n"
            "- Low-pass Alpha is a simplified ISI model, not a real PCIe channel.\n"
            "- Lossless passes the TX waveform through unchanged.\n"
            "- Low-pass + Reflection adds one delayed echo of the low-pass output.\n"
            "- Lossy Line is a uniform line with conductor and dielectric loss, set by its loss in dB.\n"
            "- Lossy Line + Reflection adds one delayed echo of the line's output.\n"
            "- Custom Impulse uses an impulse response loaded from a CSV file.\n"
            "- S-parameters uses a measured or simulated channel from a .s2p or .s4p file.\n"
            "- Cascaded Parts joins packages, boards and connectors, with the reflections between them.\n"
            "- Noise is white and Gaussian, and is added at the receiver input. Jitter moves each transmitted edge.\n"
            "- Crosstalk is what the transitions of one neighboring lane add. CTLE amplifies it, and DFE cannot remove it.\n"
            "- Errors are counted in one short bit sequence. They do not give a bit error rate.\n"
            "- The simplified CTLE provides high-frequency boost. The PCIe reference CTLE uses published poles and zeros.\n"
            "- DFE operates at symbol rate. It uses previous slicer decisions to subtract post-cursor ISI.\n"
            "- DFE sign convention: corrected[n] = sample[n] - tap * decision[n-1].\n\n"
            "Note:\n"
            "- This is a teaching simulator, not a PCIe compliance tool."
        ))
        msg.exec_()

    def get_target_rx_wave(self, rx_results):
        if "CTLE" in self.rx_view_mode:
            return rx_results["ctle_wave"]
        elif "DFE" in self.rx_view_mode:
            return rx_results["ctle_wave"]
        else:
            return rx_results["ch_wave"]

    def update_eye_title(self):
        title = {
            "Channel": "Eye Diagram after Channel",
            "CTLE": "Eye Diagram after CTLE",
            "DFE": "DFE Correction of Each Sample",
        }[self.nrz_rx_stage()]
        set_eye_title(self.eye_plot, title, "eye closed at this sampling phase" if self.is_nrz_eye_closed() else "")

    def is_nrz_eye_closed(self):
        return self.eye_metrics.get("eye_height", 0.0) <= 0.0

    def should_update_realtime_eye(self):
        if self.realtime_eye_timer.hasExpired(REALTIME_EYE_INTERVAL_MS):
            self.realtime_eye_timer.restart()
            return True
        return False

    def nrz_config(self):
        """Simulation settings for the current NRZ controls."""
        return NrzSimulationConfig(
            symbols=self.symbols,
            spb=SPB,
            pre_db=self.pre_db_current,
            de_db=self.de_db_current,
            channel_alpha=self.channel_alpha_current,
            channel=self.channel_menu.channel_config(self.channel_alpha_current),
            ctle_gain=self.ctle_boost_current,
            ctle_alpha=CTLE_ALPHA,
            reference_ctle=self.ctle_menu.reference(),
            dfe_taps=[self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current],
            sampling_phase=self.sampling_phase_current,
            eye_ui=EYE_UI,
            noise_rms=self.noise_rms_current,
            jitter_rms=self.jitter_rms_current,
            jitter_dj=self.jitter_dj_current,
            jitter_dcd=self.jitter_dcd_current,
            crosstalk=self.crosstalk_menu.crosstalk(),
        )

    def update_nrz_realtime(self):
        self.nrz_preset_table.schedule_update()
        self.nrz_statistical.schedule_update()
        self.nrz_compare.schedule_update()
        self.nrz_sweep.schedule_update()
        self.nrz_tap_map.schedule_update()
        self.nrz_jitter.schedule_update()
        self.channel_menu.update_chart(self.channel_alpha_current, self.nrz_cursor_stages, self.nrz_ctle)
        config = self.nrz_config()
        res = run_simulation(config)
        rx_wave = res.ctle_wave if ("CTLE" in self.rx_view_mode or "DFE" in self.rx_view_mode) else res.ch_wave

        self.update_waveform(res.tx_wave, res.ch_wave, rx_wave if "Channel" not in self.rx_view_mode else None)

        if self.should_update_realtime_eye():
            if "DFE" in self.rx_view_mode:
                self.update_dfe_sample_plot(res)
                self.eye_metrics = res.dfe_eye_metrics
            elif "CTLE" in self.rx_view_mode:
                self.update_eye(rx_wave, sampling_phase=config.sampling_phase, max_traces=REALTIME_EYE_TRACES)
                self.eye_metrics = res.ctle_eye_metrics
            else:
                self.update_eye(rx_wave, sampling_phase=config.sampling_phase, max_traces=REALTIME_EYE_TRACES)
                self.eye_metrics = res.channel_eye_metrics
            self.update_eye_title()
            self.update_info()
        self.after_redraw()

    def redraw_all(self):
        self.nrz_preset_table.schedule_update()
        self.nrz_statistical.schedule_update()
        self.nrz_compare.schedule_update()
        self.nrz_sweep.schedule_update()
        self.nrz_tap_map.schedule_update()
        self.nrz_jitter.schedule_update()
        self.channel_menu.update_chart(self.channel_alpha_current, self.nrz_cursor_stages, self.nrz_ctle)
        config = self.nrz_config()
        res = run_simulation(config)
        rx_wave = res.ctle_wave if ("CTLE" in self.rx_view_mode or "DFE" in self.rx_view_mode) else res.ch_wave

        self.update_waveform(res.tx_wave, res.ch_wave, rx_wave if "Channel" not in self.rx_view_mode else None)
        if "DFE" in self.rx_view_mode:
            self.update_dfe_sample_plot(res)
            self.eye_metrics = res.dfe_eye_metrics
        elif "CTLE" in self.rx_view_mode:
            self.update_eye(rx_wave, sampling_phase=config.sampling_phase, max_traces=MAX_EYE_TRACES)
            self.eye_metrics = res.ctle_eye_metrics
        else:
            self.update_eye(rx_wave, sampling_phase=config.sampling_phase, max_traces=MAX_EYE_TRACES)
            self.eye_metrics = res.channel_eye_metrics
        self.update_eye_title()
        self.update_info()
        self.after_redraw()

    def full_refresh(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.sync_ui_from_state(update_edits=True)
            self.redraw_all()

    def update_waveform(self, tx_wave, ch_wave, rx_wave=None):
        length = PLOT_BITS * SPB
        t = np.arange(length) / SPB

        self.tx_curve.setData(t, tx_wave[:length])
        self.ch_curve.setData(t, ch_wave[:length])

        if rx_wave is not None:
            self.rx_curve.setData(t, rx_wave[:length])
        else:
            self.rx_curve.setData([], [])

        ymax = max(
            1.3,
            float(np.max(np.abs(tx_wave[:length]))),
            float(np.max(np.abs(ch_wave[:length]))),
        )
        if rx_wave is not None:
            ymax = max(ymax, float(np.max(np.abs(rx_wave[:length]))))

        ymax *= 1.1
        self.wave_zoom.show("wave", (0, PLOT_BITS), (-ymax, ymax))
        self.units.for_tab(is_pam4=False).show_on(self.wave_plot)

    def update_eye(self, wave, sampling_phase, max_traces=MAX_EYE_TRACES):
        self.dfe_plot.hide()
        if self.density_eye:
            self.update_eye_density(wave, sampling_phase)
        else:
            self.eye_density.hide()
            self.update_eye_line(wave, sampling_phase, max_traces=max_traces)

    def update_eye_density(self, wave, sampling_phase):
        """Draw every bit after the warm-up, not only the max_traces of the line eye."""
        starts = select_phase_centered_trace_starts(
            len(wave), SPB, sampling_phase, BIT_COUNT, NRZ_WARMUP_SYMBOLS
        )
        self.eye_curve.setData([], [])
        self.eye_curve.hide()
        self.eye_sample_line.show()
        self.eye_plot.setLabel("bottom", "UI")
        self.units.for_tab(is_pam4=False).show_on(self.eye_plot)
        ymax = max(1.3, float(np.max(np.abs(wave)))) * 1.1
        self.eye_density.show_traces(wave, starts, ymax)
        self.eye_zoom.show("eye", (0, EYE_UI), (-ymax, ymax))

    def update_eye_line(self, wave, sampling_phase, max_traces=MAX_EYE_TRACES):
        self.eye_curve.show()
        self.eye_sample_line.show()
        self.eye_plot.setLabel("bottom", "UI")
        self.units.for_tab(is_pam4=False).show_on(self.eye_plot)
        self.eye_curve.setPen(pg.mkPen((50, 150, 255, 100)))
        self.eye_curve.setSymbol(None)

        sampled_starts = select_phase_centered_trace_starts(
            len(wave), SPB, sampling_phase, max_traces, NRZ_WARMUP_SYMBOLS
        )
        if sampled_starts.size == 0:
            self.eye_curve.setData([], [])
            self.eye_zoom.show("eye", (0, EYE_UI), (-1.3, 1.3))
            return

        seg_len = 2 * SPB
        x = np.arange(seg_len, dtype=float) / SPB
        x_block = np.concatenate([x, [np.nan]])
        x_all = np.tile(x_block, sampled_starts.size)

        y_all = np.empty(sampled_starts.size * (seg_len + 1), dtype=float)
        for idx, s in enumerate(sampled_starts):
            base = idx * (seg_len + 1)
            y_all[base:base + seg_len] = wave[s:s + seg_len]
            y_all[base + seg_len] = np.nan

        self.eye_curve.setData(x_all, y_all)

        ymax = max(1.3, float(np.max(np.abs(wave))))
        ymax *= 1.1
        self.eye_zoom.show("eye", (0, EYE_UI), (-ymax, ymax))

    def update_dfe_sample_plot(self, res):
        """Show the samples before and after the DFE."""
        self.eye_curve.setData([], [])
        self.eye_curve.hide()
        self.eye_density.hide()
        self.eye_sample_line.hide()
        self.eye_plot.setLabel("bottom", "Bit / UI")
        units = self.units.for_tab(is_pam4=False)
        units.show_on(self.eye_plot)
        self.dfe_plot.draw(
            res, self.symbols, SPB, self.sampling_phase_current, NRZ_WARMUP_SYMBOLS,
            thresholds=[0.0], levels=[-1.0, 1.0], units=units,
        )

    def update_eye_metrics(self, wave, sampling_phase, rx_results=None):
        is_dfe = rx_results is not None and "DFE" in self.rx_view_mode
        self.eye_metrics = calculate_eye_metrics(
            wave,
            rx_results=rx_results,
            is_dfe=is_dfe,
            reference_symbols=self.symbols,
            eye_ui=EYE_UI,
            spb=SPB,
            sampling_phase=sampling_phase,
        )

    def update_info(self):
        c0, _, _, _, _, _ = calc_levels(self.cm1_current, self.cp1_current)

        def set_item(r, c, label_text, value_text):
            self.status_panel.set_text((r, c), label_text, value_text, NRZ_STATUS_TIPS)

        set_item(0, 0, "Preset:", self.current_preset)
        set_item(0, 1, "Mode:", self.control_mode)

        if "DFE" in self.rx_view_mode:
            set_item(0, 2, "RX:", "DFE Margin")
            set_tip(self.status_items[(0, 2)][1], "")
            set_item(0, 3, "CTLE:", self.ctle_menu.describe(self.ctle_boost_current))

            set_item(1, 0, "DFE:", f"{self.dfe_tap1_current:.3f} / {self.dfe_tap2_current:.3f} / {self.dfe_tap3_current:.3f}")
            set_item(1, 1, "Errors:", str(self.eye_metrics.get('error_count', 0)))
            set_item(1, 2, "", "")
        else:
            pre_de_text = f"{self.pre_db_current:.2f} / {self.de_db_current:.2f} dB"
            pre_de_tip = ""
            target = self.preset_target_if_clipped()
            if target is not None:
                pre_de_text += f" (target {target[0]:.2f} / {target[1]:.2f})"
                pre_de_tip = (
                    "The preset target cannot be reached because each tap is limited to 0.3.\n"
                    "The waveform uses the actual value, not the target."
                )
            set_item(0, 2, "Pre/De:", pre_de_text)
            set_tip(self.status_items[(0, 2)][1], pre_de_tip)
            set_item(0, 3, "CH:", self.channel_menu.describe(self.channel_alpha_current))

            set_item(1, 0, "C-1:", f"{self.cm1_current:.4f}")
            set_item(1, 1, "C0:", f"{c0:.4f}")
            set_item(1, 2, "C+1:", f"{self.cp1_current:.4f}")

        # The same quantity in every view, so that the stages can be compared.
        units = self.units.for_tab(is_pam4=False)
        height, spread = (self.eye_metrics.get(name, 0.0) for name in ("eye_height", "center_spread"))
        set_item(1, 3, "Eye:", f"{units.voltage_cell(height)} / {units.voltage(spread)}")
        self.status_panel.set_alert((1, 3), self.is_nrz_eye_closed())
        set_tip(self.status_items[(1, 3)][1], EYE_TIP)
