"""
PAM4 Controller Mixin for PCIe TX/RX EQ Simulator.

Contains PAM4-specific UI synchronization, handlers, simulation orchestration,
plotting, and status rendering methods.
"""

import numpy as np
from PyQt5.QtWidgets import QMessageBox

from pcie_eq.tx_eq import (
    PCIE_GEN6_PRESET_TAP_TABLE,
    constrain_gen6_taps,
    calc_gen6_levels,
)
from pcie_eq.cursors import measure_cursors, pam4_tx_taps
from pcie_eq.metrics import (
    calc_pam4_eye_openings_at_phase,
    estimate_pam4_common_t_center_phase,
    calculate_pam4_eye_metrics,
)
from pcie_eq.models import Pam4SimulationConfig
from pcie_eq.pipeline import run_simulation
from pcie_eq.preset_compare import compare_pam4_presets
from pcie_eq.gui.constants import (
    SPB,
    PLOT_BITS,
    EYE_UI,
    MAX_EYE_TRACES,
    PAM4_SYMBOL_COUNT,
)
from pcie_eq.gui.random_data import pam4_symbols_from_random

__all__ = ["Pam4ControllerMixin"]


class Pam4ControllerMixin:
    """
    Mixin providing PAM4 Gen6 tab UI synchronization, handlers, simulation pipeline
    orchestration, plotting, and info panel rendering for PCIeTxEqSimulator.
    """

    def pam4_sync_ui_from_state(self, update_edits=True):
        self.set_slider_value_silent(
            self.pam4_slider_cm2["slider"], int(self.pam4_cm2_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_cm1["slider"], int(self.pam4_cm1_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_cp1["slider"], int(self.pam4_cp1_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_alpha["slider"], int(self.pam4_alpha_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_noise["slider"], int(self.pam4_noise_rms_current * 1000)
        )
        self.set_slider_value_silent(
            self.pam4_slider_jitter["slider"], int(self.pam4_jitter_rms_current * 1000)
        )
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
            (self.pam4_slider_noise["edit"], f"{self.pam4_noise_rms_current:.3f}"),
            (self.pam4_slider_jitter["edit"], f"{self.pam4_jitter_rms_current:.3f}"),
        ]
        for edit, text in edit_rows:
            if not edit.hasFocus():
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
            cm2 = self.pam4_slider_cm2["slider"].value() / 1000
            cm1 = self.pam4_slider_cm1["slider"].value() / 1000
            cp1 = self.pam4_slider_cp1["slider"].value() / 1000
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
            self.pam4_noise_rms_current = self.pam4_slider_noise["slider"].value() / 1000
            self.pam4_jitter_rms_current = self.pam4_slider_jitter["slider"].value() / 1000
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
            except ValueError:
                self.pam4_sync_ui_from_state(update_edits=True)
                return
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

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
            self.pam4_jitter_rms_current = 0.0
            self.pam4_channel_menu.reset()
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def on_pam4_channel_menu_change(self):
        with self.ui_sync() as active:
            if not active:
                return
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
        msg.setText("PAM4 Teaching Simulator Detailed Information")
        msg.setInformativeText(
            "Teaching Focus:\n"
            "- PAM4 uses four levels and three eyes.\n"
            "- This tab uses a simplified 4-tap FIR concept.\n"
            "- C0 is calculated from C-2 / C-1 / C+1.\n"
            "- Levels: Va, Vb, Vc1, Vc2, Vd.\n"
            "- Ratios: Va/Vd, Vb/Vd, Vc1/Vd, Vc2/Vd.\n"
            "- Metrics: De-emphasis, Preshoot 1, Preshoot 2, Boost.\n\n"
            "Eye Modes:\n"
            "- Raw Eye: Superimposes traces directly.\n"
            "- Common t_center Eye: Estimates one shared sampling phase that maximizes the minimum upper/middle/lower eye opening, then slices the 2 UI eye around that shared t_center. It does not independently align each PAM4 eye.\n\n"
            "Noise, Jitter and Errors:\n"
            "- Noise is white and Gaussian, and is added at the receiver input. Jitter moves each transmitted edge.\n"
            "- The sampling phase and the three slicer thresholds are set without the noise.\n"
            "- Errors are wrong symbols in one short sequence. They do not give an error rate, and there is no FEC.\n\n"
            "This is simplified visualization only. This is not a PCIe compliance calculator."
        )
        msg.exec_()

    def pam4_full_refresh(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.pam4_sync_ui_from_state(update_edits=True)
            self.pam4_redraw_all()

    def pam4_cursor_stages(self, response):
        """Cursors at the common t_center phase. The PAM4 tab has no receiver EQ."""
        taps = pam4_tx_taps(self.pam4_cm2_current, self.pam4_cm1_current, self.pam4_cp1_current)
        return {"Channel": measure_cursors(response, taps, self.pam4_t_center_phase, SPB)}

    def compare_pam4_presets_now(self):
        return "Channel", compare_pam4_presets(self.pam4_config())

    def apply_compared_pam4_preset(self, result):
        with self.ui_sync() as active:
            if not active:
                return
            self.apply_gen6_preset(result.preset)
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
        )

    def pam4_redraw_all(self):
        self.pam4_preset_table.schedule_update()
        res = run_simulation(self.pam4_config())
        self.pam4_t_center_phase = res.t_center_phase
        self.pam4_t_center_score = res.t_center_score
        self.pam4_eye_metrics = res.pam4_eye_metrics
        self.pam4_symbol_errors = res.symbol_errors
        self.pam4_measured_symbols = res.measured_symbols

        self.pam4_channel_menu.update_chart(self.pam4_alpha_current, self.pam4_cursor_stages)
        self.update_pam4_waveform(res.tx_wave, res.ch_wave)
        self.update_pam4_eye(res.ch_wave)
        self.update_pam4_info()

    @staticmethod
    def pam4_y_limit(wave):
        """Fixed scale, widened only when a reflection pushes the wave beyond it."""
        return max(1.4, 1.1 * float(np.max(np.abs(wave))))

    def update_pam4_waveform(self, tx_wave, ch_wave):
        length = PLOT_BITS * SPB
        t = np.arange(length) / SPB

        self.pam4_tx_curve.setData(t, tx_wave[:length])
        self.pam4_ch_curve.setData(t, ch_wave[:length])
        self.pam4_wave_plot.setXRange(0, PLOT_BITS)
        ymax = self.pam4_y_limit(ch_wave[:length])
        self.pam4_wave_plot.setYRange(-ymax, ymax)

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
        phase = int(np.clip(self.pam4_t_center_phase, 0, SPB - 1))

        center_positions = np.arange(20 * SPB + phase, len(wave), SPB, dtype=int)
        trace_starts = center_positions - half_seg
        self.draw_pam4_eye(wave, trace_starts[
            (trace_starts >= 0) & (trace_starts + seg_len <= len(wave))
        ])

    def draw_pam4_eye(self, wave, trace_starts):
        """Draw all traces as a density image, or up to MAX_EYE_TRACES of them as lines."""
        self.pam4_eye_plot.setXRange(0, EYE_UI, padding=0)
        self.pam4_eye_density.hide()
        self.pam4_eye_curve.setVisible(not self.density_eye)
        if trace_starts.size == 0:
            self.pam4_eye_curve.setData([], [])
            self.pam4_eye_plot.setYRange(-1.4, 1.4)
            return

        ymax = self.pam4_y_limit(wave)
        self.pam4_eye_plot.setYRange(-ymax, ymax)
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
        (
            c0,
            va,
            vb,
            vc1,
            vc2,
            vd,
            pre1_db,
            pre2_db,
            de_db,
            boost_db,
        ) = calc_gen6_levels(
            self.pam4_cm2_current,
            self.pam4_cm1_current,
            self.pam4_cp1_current,
        )
        tap_sum = (
            abs(self.pam4_cm2_current)
            + abs(self.pam4_cm1_current)
            + abs(c0)
            + abs(self.pam4_cp1_current)
        )
        if vd > 0:
            va_ratio = va / vd
            vb_ratio = vb / vd
            vc1_ratio = vc1 / vd
            vc2_ratio = vc2 / vd
        else:
            va_ratio = vb_ratio = vc1_ratio = vc2_ratio = 0.0
        t_center_ui = self.pam4_t_center_phase / SPB

        def set_item(r, c, label_text, value_text):
            lbl, val = self.pam4_status_items[(r, c)]
            if label_text:
                lbl.setText(label_text)
                lbl.show()
                val.setText(value_text)
                val.show()
            else:
                lbl.hide()
                val.hide()

        set_item(0, 0, "Preset:", self.gen6_preset_current)
        # The eye mode is already shown by its menu below the panel.
        set_item(0, 1, "Errors:", str(self.pam4_symbol_errors))
        self.pam4_status_items[(0, 1)][1].setToolTip(
            f"Wrong symbols out of {self.pam4_measured_symbols}, with one slicer threshold in the middle of each eye.\n"
            "This is a count for one short sequence, not a symbol error rate."
        )
        set_item(0, 2, "CH:", self.pam4_channel_menu.describe(self.pam4_alpha_current))
        set_item(0, 3, "tC:", f"{t_center_ui:.3f} UI")

        set_item(1, 0, "Taps:", f"{self.pam4_cm2_current:.3f} / {self.pam4_cm1_current:.3f} / {c0:.3f} / {self.pam4_cp1_current:.3f}")
        set_item(1, 1, "U/M/L:", f"{self.pam4_eye_metrics['upper_eye']:.3f} / {self.pam4_eye_metrics['middle_eye']:.3f} / {self.pam4_eye_metrics['lower_eye']:.3f}")
        set_item(1, 2, "Min Eye:", f"{self.pam4_eye_metrics['minimum_eye']:.4f}")
        set_item(1, 3, "Spread:", f"{self.pam4_eye_metrics['center_spread']:.4f}")
