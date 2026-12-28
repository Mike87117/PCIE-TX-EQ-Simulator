"""
PAM4 Controller Mixin for PCIe TX/RX EQ Simulator.

Contains PAM4-specific UI synchronization, handlers, simulation orchestration,
plotting, and status rendering methods.
"""

from dataclasses import replace

import numpy as np
from PyQt5.QtWidgets import QMessageBox

from pcie_eq.tx_eq import (
    PCIE_GEN6_PRESET_TAP_TABLE,
    constrain_gen6_taps,
    calc_gen6_levels,
)
from pcie_eq.auto_tune import auto_pam4_dfe_taps, measure_config_channel
from pcie_eq.eq_search import auto_ctle
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI
from pcie_eq.cursors import apply_dfe_to_cursors, measure_cursors, pam4_tx_taps
from pcie_eq.metrics import (
    calc_pam4_eye_openings_at_phase,
    estimate_pam4_common_t_center_phase,
    calculate_pam4_eye_metrics,
)
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pipeline import PAM4_WARMUP_SYMBOLS, run_simulation
from pcie_eq.pam4_rx import PAM4_LEVELS
from pcie_eq.pcie6_dfe import FIRST_TAP_LIMIT, PCIE6_TAPS, WEIGHTED_SUM_LIMIT, pcie6_tap_ratios
from pcie_eq.preset_compare import compare_pam4_presets, statistical_config
from pcie_eq.rx_eq import apply_ctle
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.gui.constants import (
    SPB,
    PLOT_BITS,
    EYE_UI,
    MAX_EYE_TRACES,
    PAM4_SYMBOL_COUNT,
)
from pcie_eq.gui.ctle_menu import PCIE_REFERENCE
from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.help_texts import PAM4_MIN_EYE_TIP, PAM4_STATUS_TIPS, PAM4_TIME_TIP
from pcie_eq.gui.preset_table import format_numbers
from pcie_eq.gui.random_data import pam4_symbols_from_random
from pcie_eq.gui.tab_layout import set_eye_title
from pcie_eq.gui.value_edit import format_rms

__all__ = ["Pam4ControllerMixin"]


class Pam4ControllerMixin:
    """
    Mixin providing PAM4 Gen6 tab UI synchronization, handlers, simulation pipeline
    orchestration, plotting, and info panel rendering for PCIeTxEqSimulator.
    """

    def pam4_sync_ui_from_state(self, update_edits=True):
        self.set_slider_value_silent(
            self.pam4_slider_cm2["slider"], round(self.pam4_cm2_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_cm1["slider"], round(self.pam4_cm1_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_cp1["slider"], round(self.pam4_cp1_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_alpha["slider"], round(self.pam4_alpha_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_noise["slider"], round(self.pam4_noise_rms_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_jitter["slider"], round(self.pam4_jitter_rms_current * 1000)
        )
        self.set_slider_value_silent(self.pam4_slider_dj["slider"], round(self.pam4_jitter_dj_current * 1000))
        self.set_slider_value_silent(self.pam4_slider_dcd["slider"], round(self.pam4_jitter_dcd_current * 1000))
        self.set_slider_value_silent(
            self.pam4_slider_ctle["slider"], round(self.pam4_ctle_boost_current * 1000)
        )
        self.pam4_ctle_menu.sync()
        for row, tap in zip(self.pam4_slider_dfe, self.pam4_dfe_taps_current):
            self.set_slider_value_silent(row["slider"], round(tap * 1000))
        self.pam4_tap_count_combo.blockSignals(True)
        try:
            self.pam4_tap_count_combo.setCurrentIndex(len(self.pam4_dfe_taps_current) == PCIE6_TAPS)
        finally:
            self.pam4_tap_count_combo.blockSignals(False)
        self.pam4_rx_view_combo.blockSignals(True)
        try:
            self.pam4_rx_view_combo.setCurrentText(self.pam4_rx_view_mode)
        finally:
            self.pam4_rx_view_combo.blockSignals(False)
        self.gen6_preset_combo.blockSignals(True)
        try:
            target = self.gen6_preset_current
            idx = self.gen6_preset_combo.findText(target)
            if idx >= 0:
                self.gen6_preset_combo.setCurrentIndex(idx)
        finally:
            self.gen6_preset_combo.blockSignals(False)
        self.pam4_eye_mode_combo.blockSignals(True)
        try:
            target_mode = "Common t_center Eye" if self.pam4_eye_mode == "centered" else "Raw Eye"
            idx = self.pam4_eye_mode_combo.findText(target_mode)
            if idx >= 0:
                self.pam4_eye_mode_combo.setCurrentIndex(idx)
        finally:
            self.pam4_eye_mode_combo.blockSignals(False)

        if not update_edits:
            return

        edit_rows = [
            (self.pam4_slider_cm2["edit"], f"{self.pam4_cm2_current:.4f}"),
            (self.pam4_slider_cm1["edit"], f"{self.pam4_cm1_current:.4f}"),
            (self.pam4_slider_cp1["edit"], f"{self.pam4_cp1_current:.4f}"),
            (self.pam4_slider_alpha["edit"], f"{self.pam4_alpha_current:.3f}"),
            (self.pam4_slider_noise["edit"], format_rms(self.pam4_noise_rms_current)),
            (self.pam4_slider_jitter["edit"], format_rms(self.pam4_jitter_rms_current)),
            (self.pam4_slider_dj["edit"], format_rms(self.pam4_jitter_dj_current)),
            (self.pam4_slider_dcd["edit"], format_rms(self.pam4_jitter_dcd_current)),
            (self.pam4_slider_ctle["edit"], f"{self.pam4_ctle_boost_current:.3f}"),
            *((row["edit"], f"{tap:.3f}") for row, tap in zip(self.pam4_slider_dfe, self.pam4_dfe_taps_current)),
        ]
        for edit, text in edit_rows:
            if not edit.is_being_typed():
                self.set_edit_text_silent(edit, text)

    def apply_gen6_preset(self, preset_name):
        if preset_name == "Custom":
            self.gen6_preset_current = "Custom"
            return

        if preset_name in PCIE_GEN6_PRESET_TAP_TABLE:
            self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current = (
                PCIE_GEN6_PRESET_TAP_TABLE[preset_name]
            )
            self.gen6_preset_current = preset_name

    def on_gen6_preset_change(self, _index):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.apply_gen6_preset(self.gen6_preset_combo.currentText())
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def set_gen6_custom_preset(self):
        self.gen6_preset_current = "Custom"

    def on_pam4_slider_change(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.set_gen6_custom_preset()
            cm2 = self.slider_value(self.pam4_slider_cm2, self.pam4_cm2_current)
            cm1 = self.slider_value(self.pam4_slider_cm1, self.pam4_cm1_current)
            cp1 = self.slider_value(self.pam4_slider_cp1, self.pam4_cp1_current)
            self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current = (
                constrain_gen6_taps(cm2, cm1, cp1)
            )
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_alpha_slider_change(self):
        """The channel is not part of the TX preset, so the preset stays selected."""
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_alpha_current = self.pam4_slider_alpha["slider"].value() / 1000
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_impairment_slider_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_noise_rms_current = self.slider_value(self.pam4_slider_noise, self.pam4_noise_rms_current)
            self.pam4_jitter_rms_current = self.slider_value(self.pam4_slider_jitter, self.pam4_jitter_rms_current)
            self.pam4_jitter_dj_current = self.slider_value(self.pam4_slider_dj, self.pam4_jitter_dj_current)
            self.pam4_jitter_dcd_current = self.slider_value(self.pam4_slider_dcd, self.pam4_jitter_dcd_current)
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_edit_change(self, target):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            try:
                if target == "cm2":
                    self.set_gen6_custom_preset()
                    value = float(self.pam4_slider_cm2["edit"].text())
                    self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current = (
                        constrain_gen6_taps(value, self.pam4_cm1_current, self.pam4_cp1_current)
                    )
                elif target == "cm1":
                    self.set_gen6_custom_preset()
                    value = float(self.pam4_slider_cm1["edit"].text())
                    self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current = (
                        constrain_gen6_taps(self.pam4_cm2_current, value, self.pam4_cp1_current)
                    )
                elif target == "cp1":
                    self.set_gen6_custom_preset()
                    value = float(self.pam4_slider_cp1["edit"].text())
                    self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current = (
                        constrain_gen6_taps(self.pam4_cm2_current, self.pam4_cm1_current, value)
                    )
                elif target == "alpha":
                    value = float(self.pam4_slider_alpha["edit"].text())
                    self.pam4_alpha_current = float(np.clip(value, 0.001, 0.3))
                elif target == "noise":
                    value = float(self.pam4_slider_noise["edit"].text())
                    self.pam4_noise_rms_current = float(np.clip(value, 0.0, 0.2))
                elif target == "jitter":
                    value = float(self.pam4_slider_jitter["edit"].text())
                    self.pam4_jitter_rms_current = float(np.clip(value, 0.0, 0.1))
                elif target == "dj":
                    value = float(self.pam4_slider_dj["edit"].text())
                    self.pam4_jitter_dj_current = float(np.clip(value, 0.0, MAX_DJ_UI))
                elif target == "dcd":
                    value = float(self.pam4_slider_dcd["edit"].text())
                    self.pam4_jitter_dcd_current = float(np.clip(value, 0.0, MAX_DCD_UI))
            except ValueError:
                self.pam4_sync_ui_from_state(update_edits=True)
                return
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def show_changed_pam4_rx_stage(self, before):
        """Switch to the first view that shows what was changed. Otherwise the plots would not react."""
        if self.pam4_dfe_taps_current != before[1:]:
            self.pam4_rx_view_mode = "DFE (Sample Margin)"
        elif self.pam4_ctle_boost_current != before[0] and self.pam4_rx_stage() == "Channel":
            self.pam4_rx_view_mode = "CTLE"

    def on_pam4_rx_slider_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            before = [self.pam4_ctle_boost_current, *self.pam4_dfe_taps_current]
            self.pam4_ctle_boost_current, *self.pam4_dfe_taps_current = map(
                self.slider_value, [self.pam4_slider_ctle, *self.pam4_slider_dfe], before
            )
            # Only the first three taps have a slider.
            self.pam4_dfe_taps_current += before[4:]
            self.show_changed_pam4_rx_stage(before)
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_rx_edit_change(self, index):
        """Index 0 is the CTLE box, and 1 to 3 are the DFE taps."""
        with self.ui_sync() as active:
            if not active:
                return
            before = [self.pam4_ctle_boost_current, *self.pam4_dfe_taps_current]
            row = [self.pam4_slider_ctle, *self.pam4_slider_dfe][index]
            try:
                value = float(row["edit"].text())
            except ValueError:
                self.pam4_sync_ui_from_state(update_edits=True)
                return
            if index == 0:
                self.pam4_ctle_boost_current = float(np.clip(value, 0.0, 1.0))
            else:
                self.pam4_dfe_taps_current[index - 1] = float(np.clip(value, -0.5, 0.5))
            self.show_changed_pam4_rx_stage(before)
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_ctle_menu_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            if self.pam4_rx_stage() == "Channel":
                self.pam4_rx_view_mode = "CTLE"
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_rx_view_change(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_rx_view_mode = self.pam4_rx_view_combo.currentText()
            self.pam4_redraw_all()

    def on_pam4_reset_rx(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_ctle_boost_current = 0.0
            self.pam4_ctle_menu.reset()
            self.pam4_dfe_taps_current = [0.0, 0.0, 0.0]
            self.pam4_dfe_hint.forget()
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_tap_count_change(self):
        """Keep the first three taps, unless Auto DFE has set them. The others are always set automatically."""
        with self.ui_sync() as active:
            if not active:
                return
            self.undo_history.begin_step()
            taps, is_auto = self.pam4_dfe_taps_current, self.pam4_dfe_hint.is_auto_result()
            count = PCIE6_TAPS if self.pam4_tap_count_combo.currentIndex() else 3
            tuned = auto_pam4_dfe_taps(replace(self.pam4_config(), dfe_taps=[0.0] * count))
            self.pam4_dfe_taps_current = tuned if is_auto else taps[:3] + tuned[3:]
            if is_auto:
                self.pam4_dfe_hint.remember()
            self.pam4_rx_view_mode = "DFE (Sample Margin)"
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_auto_dfe(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_dfe_taps_current = auto_pam4_dfe_taps(self.pam4_config())
            self.pam4_dfe_hint.remember()
            self.pam4_rx_view_mode = "DFE (Sample Margin)"
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_auto_ctle(self):
        with self.ui_sync() as active:
            if not active:
                return
            stage = "DFE" if self.pam4_rx_stage() == "DFE" else "CTLE"
            with self.wait_cursor():
                tuned = auto_ctle(self.pam4_config(), stage, DEFAULT_TARGET["PAM4"])
            self.pam4_ctle_menu.set_adc(tuned.reference_ctle.adc_db)
            if stage == "DFE":
                self.pam4_dfe_taps_current = tuned.dfe_taps
                self.pam4_dfe_hint.remember()
            else:
                self.pam4_rx_view_mode = "CTLE"
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def pam4_rx_stage(self):
        """The stage selected in the RX view menu, as named in the simulation result."""
        return next((stage for stage in ("CTLE", "DFE") if stage in self.pam4_rx_view_mode), "Channel")

    def on_pam4_generate_new_waveform(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_symbols = pam4_symbols_from_random(PAM4_SYMBOL_COUNT, rng=self.pattern_rng)
            self.pam4_redraw_all()

    def on_pam4_reset_eq(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.gen6_preset_current = "Q0"
            self.pam4_cm2_current = 0.0
            self.pam4_cm1_current = 0.0
            self.pam4_cp1_current = 0.0
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_reset_channel(self):
        if self.syncing_ui:
            return
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_alpha_current = 0.08
            self.pam4_noise_rms_current = 0.0
            self.pam4_jitter_rms_current = self.pam4_jitter_dj_current = self.pam4_jitter_dcd_current = 0.0
            self.pam4_crosstalk_menu.reset()
            self.pam4_channel_menu.reset()
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_channel_menu_change(self):
        """Also for the crosstalk menu."""
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_ctle_menu.sync()  # The data rate may have changed.
            self.pam4_redraw_all()

    def on_pam4_eye_mode_change(self, _index):
        if self.syncing_ui:
            return
        self.pam4_eye_mode = (
            "centered" if self.pam4_eye_mode_combo.currentText() == "Common t_center Eye" else "raw"
        )
        self.pam4_redraw_all()

    def on_toggle_pam4_detail(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("PAM4 TX EQ Details")
        msg.setIcon(QMessageBox.Information)
        msg.setText(translate("PAM4 Teaching Simulator Detailed Information"))
        msg.setInformativeText(translate(
            "Teaching Focus:\n"
            "- PAM4 uses four levels and three eyes.\n"
            "- This tab uses a simplified 4-tap FIR concept.\n"
            "- C0 is calculated from C-2 / C-1 / C+1.\n"
            "- Levels: Va, Vb, Vc1, Vc2, Vd.\n"
            "- Ratios: Va/Vd, Vb/Vd, Vc1/Vd, Vc2/Vd.\n"
            "- Metrics: De-emphasis, Preshoot 1, Preshoot 2, Boost.\n\n"
            "Eye Modes:\n"
            "- Raw Eye: Superimposes traces directly.\n"
            "- Common t_center Eye: Estimates one shared sampling phase that maximizes the minimum upper/middle/lower eye opening among the phases with the fewest wrong symbols, then slices the 2 UI eye around that shared t_center. It does not independently align each PAM4 eye.\n\n"
            "Receiver EQ:\n"
            "- CTLE raises high frequencies, and the noise and crosstalk with them.\n"
            "- DFE subtracts what the last 3 or 16 decided levels add to the current symbol. "
            "A wrong decision can therefore cause more errors.\n"
            "- The simplified CTLE is weaker than the CTLE of PCIe 6.0. The PCIe reference CTLE uses published poles and zeros.\n"
            "- PCIe 6.0 uses 16 DFE taps. Its limits keep one wrong decision from causing many more: "
            "the first tap stays below 0.55 of the main cursor, and a weighted sum of all taps below 0.85.\n\n"
            "Noise, Jitter, Crosstalk and Errors:\n"
            "- Noise is white and Gaussian, and is added at the receiver input. Jitter moves each transmitted edge.\n"
            "- Crosstalk is what the transitions of one neighboring lane add. DFE cannot remove it.\n"
            "- The sampling phase and the three slicer thresholds are set without the noise and the crosstalk.\n"
            "- The sampling phase is the best one after CTLE, or in the DFE view after a DFE with the best taps for each phase. "
            "It does not follow the DFE taps in use.\n"
            "- Errors are wrong symbols and wrong Gray-coded bits in one short sequence. They do not give an error rate, and there is no FEC.\n\n"
            "This is simplified visualization only. This is not a PCIe compliance calculator."
        ))
        msg.exec_()

    def pam4_full_refresh(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def pam4_ctle(self, wave):
        """Apply the CTLE that is in use to a waveform."""
        return apply_ctle(wave, self.pam4_ctle_boost_current, reference=self.pam4_ctle_menu.reference(), spb=SPB)

    def pam4_cursor_stages(self, response):
        """Cursors at the common t_center phase after the channel, the CTLE, and the DFE."""
        taps = pam4_tx_taps(self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current)
        phase = self.pam4_t_center_phase
        after_ctle = measure_cursors(
            response, taps, phase, SPB, self.pam4_ctle_boost_current, reference_ctle=self.pam4_ctle_menu.reference()
        )
        return {
            "Channel": measure_cursors(response, taps, phase, SPB),
            "CTLE": after_ctle,
            "DFE": apply_dfe_to_cursors(after_ctle, self.pam4_dfe_taps_current),
        }

    def compare_pam4_presets_now(self):
        stage = self.pam4_rx_stage()
        return stage, compare_pam4_presets(self.pam4_config(), stage)

    def is_found_pam4_eq_in_use(self, result):
        # The phase follows from the other settings, but the phase in use can be the one of another view.
        return statistical_config(self.pam4_config(), result.stage, result.phase) == result.config

    def apply_found_pam4_eq(self, result):
        """Use a preset and a CTLE setting from the search, and show the DFE stage they were found for."""
        self.apply_compared_pam4_preset(result, with_ctle=True)

    def apply_found_pam4_rate(self, result, rate, line):
        """Use a line at a data rate, with the noise, the jitter and the equalization that belong to it."""
        with self.ui_sync() as active:
            if not active:
                return
            message = self.pam4_channel_menu.use_line(line, rate)
            self.pam4_ctle_menu.restore_state((PCIE_REFERENCE, result.config.reference_ctle.adc_db))
            self.pam4_noise_rms_current = result.config.noise_rms
            self.pam4_jitter_rms_current = result.config.jitter_rms
            self.pam4_jitter_dj_current = result.config.jitter_dj
            self.pam4_jitter_dcd_current = result.config.jitter_dcd
        self.apply_found_pam4_eq(result)
        self.tabs.setCurrentWidget(self.pam4_tab)
        if message:
            QMessageBox.warning(self, "S-parameters", message)

    def apply_compared_pam4_preset(self, result, with_ctle=False):
        """Use a compared preset together with the DFE taps it was measured with."""
        with self.ui_sync() as active:
            if not active:
                return
            self.undo_history.begin_step()
            if with_ctle:
                if result.config.reference_ctle is None:
                    self.pam4_ctle_boost_current = result.config.ctle_gain
                else:
                    self.pam4_ctle_menu.set_adc(result.config.reference_ctle.adc_db)
                self.pam4_rx_view_mode = "DFE (Sample Margin)"
            self.apply_gen6_preset(result.preset)
            if result.dfe_taps is not None:
                self.pam4_dfe_taps_current = list(result.dfe_taps)
                self.pam4_dfe_hint.remember()
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def apply_mapped_pam4_taps(self, measured):
        """Use a cell or a preset of the tap map together with the DFE taps it was measured with."""
        with self.ui_sync() as active:
            if not active:
                return
            self.undo_history.begin_step()
            if measured.preset is None:
                self.set_gen6_custom_preset()
                self.pam4_cm1_current, self.pam4_cp1_current = measured.cm1, measured.cp1
            else:
                self.apply_gen6_preset(measured.preset)
            if measured.dfe_taps is not None:
                self.pam4_dfe_taps_current = list(measured.dfe_taps)
                self.pam4_dfe_hint.remember()
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def pam4_config(self):
        """Simulation settings for the current PAM4 controls."""
        return Pam4SimulationConfig(
            symbols=self.pam4_symbols,
            spb=SPB,
            cm2=self.pam4_cm2_current,
            cm1=self.pam4_cm1_current,
            cp1=self.pam4_cp1_current,
            channel_alpha=self.pam4_alpha_current,
            channel=self.pam4_channel_menu.channel_config(self.pam4_alpha_current),
            # Fixed reference, not the previous result: equal settings must give equal output.
            old_phase=SPB // 2,
            eye_ui=EYE_UI,
            noise_rms=self.pam4_noise_rms_current,
            jitter_rms=self.pam4_jitter_rms_current,
            jitter_dj=self.pam4_jitter_dj_current,
            jitter_dcd=self.pam4_jitter_dcd_current,
            crosstalk=self.pam4_crosstalk_menu.crosstalk(),
            ctle_gain=self.pam4_ctle_boost_current,
            reference_ctle=self.pam4_ctle_menu.reference(),
            dfe_taps=list(self.pam4_dfe_taps_current),
            phase_stage="DFE" if self.pam4_rx_stage() == "DFE" else "CTLE",
        )

    def pam4_redraw_all(self):
        self.pam4_preset_table.schedule_update()
        self.pam4_statistical.schedule_update()
        self.pam4_compare.schedule_update()
        self.pam4_sweep.schedule_update()
        self.pam4_tap_map.schedule_update()
        self.pam4_jitter.schedule_update()
        self.pam4_error_bursts.schedule_update()
        res = run_simulation(self.pam4_config())
        self.pam4_t_center_phase = res.t_center_phase
        self.pam4_t_center_score = res.t_center_score
        stage = self.pam4_rx_stage()
        measured = res.stages[stage]
        self.pam4_eye_metrics = measured.eye_metrics
        self.pam4_symbol_errors = measured.symbol_errors
        self.pam4_bit_errors = measured.bit_errors
        self.pam4_measured_symbols = res.measured_symbols

        self.pam4_channel_menu.update_chart(self.pam4_alpha_current, self.pam4_cursor_stages, self.pam4_ctle)
        self.update_pam4_waveform(res.tx_wave, res.ch_wave, None if stage == "Channel" else res.ctle_wave)
        # The DFE works on one sample per symbol, so it has no eye diagram.
        self.pam4_eye_mode_combo.setEnabled(stage != "DFE")
        if stage == "DFE":
            self.update_pam4_dfe_plot(res)
        else:
            self.pam4_dfe_plot.hide()
            self.pam4_eye_plot.setLabel("bottom", "UI")
            set_eye_title(
                self.pam4_eye_plot,
                "PAM4 Eye Diagram after CTLE" if stage == "CTLE" else "PAM4 Eye Diagram after Simplified Channel",
                self.pam4_eye_problem(),
            )
            self.update_pam4_eye(res.ctle_wave if stage == "CTLE" else res.ch_wave)
        self.update_pam4_more_taps(stage)
        self.update_pam4_info()
        self.after_redraw()

    def update_pam4_more_taps(self, stage):
        """Show the taps without a slider, and in the DFE view how close all taps are to the limits."""
        taps = self.pam4_dfe_taps_current
        self.pam4_more_taps_label.setVisible(len(taps) == PCIE6_TAPS)
        if len(taps) != PCIE6_TAPS:
            return
        text = f"Taps 4 to 16: {format_numbers(taps[3:], 3)}"
        if stage == "DFE":
            # Only this view has the sampling phase that the taps are for.
            cursors = self.pam4_cursor_stages(measure_config_channel(self.pam4_config()))["CTLE"]
            first, weighted = pcie6_tap_ratios(taps, cursors[0])
            text += (
                f"\nPCIe 6.0 limits: tap 1 is {first:.2f} of the main cursor (at most {FIRST_TAP_LIMIT}), "
                f"the weighted sum is {weighted:.2f} (at most {WEIGHTED_SUM_LIMIT})."
            )
            # The text shows two decimals, so smaller differences are not named.
            if first > FIRST_TAP_LIMIT + 0.005 or weighted > WEIGHTED_SUM_LIMIT + 0.005:
                text += " Over the limit."
        self.pam4_more_taps_label.setText(text)

    def pam4_eye_problem(self):
        names = ("upper", "middle", "lower")
        closed = [name for name in names if self.pam4_eye_metrics[f"{name}_eye"] <= 0.0]
        if len(closed) == len(names):
            return "all eyes closed"
        return f"{' and '.join(closed)} eye{'s' * (len(closed) > 1)} closed" if closed else ""

    @staticmethod
    def pam4_y_limit(wave):
        """Fixed scale, widened only when a reflection pushes the wave beyond it."""
        return max(1.4, 1.1 * float(np.max(np.abs(wave))))

    def update_pam4_dfe_plot(self, res):
        """Show the samples before and after the DFE, and mark the wrong decisions."""
        self.pam4_eye_curve.setData([], [])
        self.pam4_eye_curve.hide()
        self.pam4_eye_density.hide()
        self.pam4_eye_plot.setLabel("bottom", "Symbol / UI")
        set_eye_title(self.pam4_eye_plot, "PAM4 DFE Correction of Each Sample", self.pam4_eye_problem())
        self.pam4_dfe_plot.draw(
            res, self.pam4_symbols, SPB, res.t_center_phase, PAM4_WARMUP_SYMBOLS,
            thresholds=res.stages["DFE"].thresholds, levels=PAM4_LEVELS, units=self.units.for_tab(is_pam4=True),
        )

    def update_pam4_waveform(self, tx_wave, ch_wave, rx_wave=None):
        length = PLOT_BITS * SPB
        t = np.arange(length) / SPB

        self.pam4_tx_curve.setData(t, tx_wave[:length])
        self.pam4_ch_curve.setData(t, ch_wave[:length])
        self.pam4_rx_curve.setData(*(([], []) if rx_wave is None else (t, rx_wave[:length])))
        ymax = self.pam4_y_limit(ch_wave[:length])
        if rx_wave is not None:
            ymax = max(ymax, self.pam4_y_limit(rx_wave[:length]))
        self.pam4_wave_zoom.show("wave", (0, PLOT_BITS), (-ymax, ymax))
        for plot in (self.pam4_wave_plot, self.pam4_eye_plot):
            self.units.for_tab(is_pam4=True).show_on(plot)

    def update_pam4_eye(self, wave):
        if self.pam4_eye_mode == "centered":
            self.update_pam4_eye_centered(wave)
        else:
            self.update_pam4_eye_raw(wave)

    def update_pam4_eye_raw(self, wave):
        seg_len = EYE_UI * SPB
        self.draw_pam4_eye(wave, np.arange(20 * SPB, len(wave) - seg_len, SPB, dtype=int))

    def update_pam4_eye_centered(self, wave):
        seg_len = EYE_UI * SPB
        half_seg = seg_len // 2
        center_positions = np.arange(20 * SPB + self.pam4_t_center_phase, len(wave), SPB, dtype=int)
        trace_starts = center_positions - half_seg
        self.draw_pam4_eye(wave, trace_starts[
            (trace_starts >= 0) & (trace_starts + seg_len <= len(wave))
        ])

    def draw_pam4_eye(self, wave, trace_starts):
        """Draw all traces as a density image, or up to MAX_EYE_TRACES of them as lines."""
        self.pam4_eye_density.hide()
        self.pam4_eye_curve.setVisible(not self.density_eye)
        if trace_starts.size == 0:
            self.pam4_eye_curve.setData([], [])
            self.pam4_eye_zoom.show("eye", (0, EYE_UI), (-1.4, 1.4), x_padding=0)
            return

        ymax = self.pam4_y_limit(wave)
        self.pam4_eye_zoom.show("eye", (0, EYE_UI), (-ymax, ymax), x_padding=0)
        if self.density_eye:
            self.pam4_eye_curve.setData([], [])
            self.pam4_eye_density.show_traces(wave, trace_starts, ymax)
            return

        if trace_starts.size > MAX_EYE_TRACES:
            idx = np.linspace(0, trace_starts.size - 1, MAX_EYE_TRACES, dtype=int)
            trace_starts = trace_starts[idx]

        seg_len = EYE_UI * SPB
        x = np.arange(seg_len, dtype=float) / SPB
        x_block = np.concatenate([x, [np.nan]])
        x_all = np.tile(x_block, trace_starts.size)

        y_all = np.empty(trace_starts.size * (seg_len + 1), dtype=float)
        for idx, s in enumerate(trace_starts):
            base = idx * (seg_len + 1)
            y_all[base:base + seg_len] = wave[s:s + seg_len]
            y_all[base + seg_len] = np.nan

        self.pam4_eye_curve.setData(x_all, y_all)

    def calc_pam4_eye_openings_at_phase(self, wave, phase):
        return calc_pam4_eye_openings_at_phase(wave, self.pam4_symbols, phase, spb=SPB)

    def estimate_pam4_common_t_center_phase(self, wave):
        return estimate_pam4_common_t_center_phase(
            wave, self.pam4_symbols, old_phase=SPB // 2, spb=SPB
        )

    def update_pam4_eye_metrics(self, wave):
        best_phase, best_score, metrics = calculate_pam4_eye_metrics(
            wave, self.pam4_symbols, old_phase=SPB // 2, spb=SPB
        )
        self.pam4_t_center_phase = int(best_phase)
        self.pam4_t_center_score = float(best_score)
        self.pam4_eye_metrics = metrics

    def update_pam4_info(self):
        c0 = calc_gen6_levels(self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current)[0]
        t_center_ui = self.pam4_t_center_phase / SPB

        def set_item(r, c, label_text, value_text):
            self.pam4_status_panel.set_text((r, c), label_text, value_text, PAM4_STATUS_TIPS)

        set_item(0, 0, "Preset:", self.gen6_preset_current)
        # The eye mode is already shown by its menu below the panel.
        set_item(0, 1, "Sym / Bit Errors:", f"{self.pam4_symbol_errors} / {self.pam4_bit_errors}")
        set_tip(
            self.pam4_status_items[(0, 1)][1],
            f"Out of {self.pam4_measured_symbols} symbols and {2 * self.pam4_measured_symbols} Gray-coded bits, "
            "with one slicer threshold in the middle of each eye.\n"
            "These are counts for one short sequence, not error rates."
        )
        set_item(0, 2, "CH:", self.pam4_channel_menu.describe(self.pam4_alpha_current))
        set_item(0, 3, "tC:", f"{t_center_ui:.3f} UI")
        set_tip(self.pam4_status_items[(0, 3)][1], PAM4_TIME_TIP)

        set_item(1, 0, "Taps:", f"{self.pam4_cm2_current:.3f} / {self.pam4_cm1_current:.3f} / {c0:.3f} / {self.pam4_cp1_current:.3f}")
        units = self.units.for_tab(is_pam4=True)
        heights = [self.pam4_eye_metrics[f"{name}_eye"] for name in ("upper", "middle", "lower")]
        # Without the unit, three relative values need one decimal less to fit.
        texts = map(units.voltage_cell, heights) if units.is_physical else (f"{height:.3f}" for height in heights)
        set_item(1, 1, "U/M/L:", " / ".join(texts) + (" mV" if units.is_physical else ""))
        set_item(1, 2, "Min Eye:", units.voltage(self.pam4_eye_metrics["minimum_eye"]))
        self.pam4_status_panel.set_alert((1, 2), self.pam4_eye_metrics["minimum_eye"] <= 0.0)
        set_tip(self.pam4_status_items[(1, 2)][1], PAM4_MIN_EYE_TIP)
        set_item(1, 3, "Spread:", units.voltage(self.pam4_eye_metrics["center_spread"]))
