"""The PAM4 tab of the overview: four levels and three eyes, of which the smallest one decides."""

import numpy as np
import pyqtgraph as pg
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QAction, QMenu, QPushButton, QSlider

from pcie_eq.auto_tune import auto_pam4_dfe_taps
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.link_page import Controls, LinkPage, Picture
from pcie_eq.gui.signal_chain import StagePanel
from pcie_eq.gui.tool_buttons import ToolButton
from pcie_eq.lessons import PAM4_EXAMPLES, PAM4_LESSONS, PAM4_START
from pcie_eq.link_result import last_stage
from pcie_eq.metrics import measure_pam4_openings
from pcie_eq.overview_texts import PAM4_TEXTS
from pcie_eq.pam4_rx import NOMINAL_THRESHOLDS, pam4_level_index
from pcie_eq.pipeline import PAM4_WARMUP_SYMBOLS
from pcie_eq.result_texts import target_name
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.tx_eq import PCIE_GEN6_PRESET_TAP_TABLE

__all__ = ["Pam4Page"]

_TARGET = DEFAULT_TARGET["PAM4"]
_PANELS = (("tx", "TX EQ"), ("channel", "Channel"), ("noise", "Noise / Jitter"), ("ctle", "CTLE"), ("dfe", "DFE"))


class Pam4Page(LinkPage):
    is_pam4 = True
    texts, target = PAM4_TEXTS, _TARGET
    lessons, examples, start, lesson_preference = PAM4_LESSONS, PAM4_EXAMPLES, PAM4_START, "pam4_lesson"
    # The two bits of each level. Neighbors differ in one bit, so that a small error makes only one bit wrong.
    level_names = "00", "01", "11", "10"
    preset_texts = ("Custom", "Q0   no EQ", *list(PCIE_GEN6_PRESET_TAP_TABLE)[1:])
    left_plot_names = "Symbol by Symbol", "One Symbol", "Waveform"
    result_name = f"Smallest of the 3 eyes\nafter {{}} at {target_name(_TARGET)}\n(1 wrong symbol in 10⁶)"
    settings = {
        "alpha": "pam4_alpha_current", "noise": "pam4_noise_rms_current", "jitter": "pam4_jitter_rms_current",
        "dj": "pam4_jitter_dj_current", "dcd": "pam4_jitter_dcd_current", "boost": "pam4_ctle_boost_current",
    }

    def __init__(self, win):
        win.pam4_dfe_plot.hide()  # First, because it also changes the axis of the eye.
        super().__init__(win)
        win.pam4_eye_plot.addItem(pg.InfiniteLine(pos=1.0, pen=pg.mkPen("y", style=Qt.DashLine)))
        for plot in (win.pam4_eye_plot, win.pam4_wave_plot):
            plot.hideButtons()
        controls = self.controls
        self._sliders = {
            *self.settings_panel.findChildren(QSlider),
            *(row["slider"] for row in (controls.alpha, controls.noise, controls.boost, controls.tap1)),
        }
        for slider in self._sliders:
            slider.sliderReleased.connect(win.on_pam4_slider_released)

    def find_controls(self):
        win = self.win
        return Controls(
            win.gen6_preset_combo, win.pam4_channel_menu, win.pam4_crosstalk_menu, win.pam4_ctle_menu, win.pam4_slider_alpha,
            win.pam4_slider_noise, win.pam4_slider_ctle, win.pam4_slider_dfe[0], self._make_panels(), win.pam4_wave_plot,
            win.pam4_eye_plot, win.pam4_eye_curve, win.pam4_eye_density, win.pam4_eye_zoom,
            # The present result, how far the link can go, and what only an expert needs.
            analysis_actions=(
                win.action_statistical_eye, win.action_compare_settings, win.action_compare_presets, None,
                win.action_parameter_sweep, win.action_compare_rates, None,
                win.action_tap_map, win.action_jitter_breakdown, win.action_tdr,
                win.action_error_bursts,
            ),
            find_action=win.action_find_best_eq, detail_slot=win.on_toggle_pam4_detail,
        )

    def _make_panels(self):
        """Move the settings of each stage from the usual arrangement into a panel."""
        win = self.win
        panels = {key: StagePanel(title, self) for key, title in _PANELS}
        for key, box in win.pam4_boxes.items():
            panels["tx" if key == "preset" else key].rows.addWidget(box)
        panels["tx"].rows.addWidget(win.btn_pam4_new_wave)
        for key, actions in (
            ("tx", (win.action_compare_presets, win.action_tap_map)), ("channel", (win.action_tdr,)),
            ("noise", (win.action_jitter_breakdown,)), ("dfe", (win.action_error_bursts,)),
        ):
            panels[key].add_tools([ToolButton(action) for action in actions])
        return panels

    def reset_button(self):
        """All resets in one button, where none of them is pressed by mistake."""
        button, tips = QPushButton("Reset"), self.texts.reset_tips
        menu = QMenu(button)
        menu.setToolTipsVisible(True)
        self.reset_actions = {}
        for key, name, slot in (
            ("transmitter", "Reset TX EQ", self.win.on_pam4_reset_eq), ("channel", "Reset Channel", self.reset_channel),
            ("receiver", "Reset RX EQ", self.reset_receiver), ("all", "Reset All", self.reset_all),
        ):
            action = self.reset_actions[key] = QAction(name, menu)
            action.triggered.connect(self.win.undo_history.begin_step)  # Also right after another change.
            action.triggered.connect(lambda _checked, slot=slot: slot())
            set_tip(action, tips[key])
            menu.addAction(action)
        menu.insertSeparator(self.reset_actions["all"])
        button.setMenu(menu)
        set_tip(button, tips["menu"])
        return button

    # ---------- Settings ----------

    def config(self):
        return self.win.pam4_config()

    def preset(self):
        return self.win.gen6_preset_current

    def use_preset(self, number):
        self.win.apply_gen6_preset(f"Q{number}")

    def tx_summary(self):
        win = self.win
        return f"C-2 {win.pam4_cm2_current:.3f}, C-1 {win.pam4_cm1_current:.3f}, C+1 {win.pam4_cp1_current:.3f}"

    def taps(self):
        return tuple(self.win.pam4_dfe_taps_current)

    def use_taps(self, taps):
        self.win.pam4_dfe_taps_current = list(taps)

    @property
    def taps_hint(self):
        return self.win.pam4_dfe_hint

    def prepare(self):
        self.controls.channel_menu.rate_combo.setCurrentText("64 GT/s")

    def auto_ctle(self):
        self.win.on_pam4_auto_ctle()

    def auto_dfe(self):
        self.win.on_pam4_auto_dfe()

    def follow_automatically(self):
        taps, is_auto = self.taps(), self.taps_hint.is_auto_result()
        if is_auto:
            self.use_taps(auto_pam4_dfe_taps(self.config()))
            self.taps_hint.remember()
        elif len(taps) > 3:
            # The ones without a slider are never chosen by hand.
            self.use_taps((*taps[:3], *auto_pam4_dfe_taps(self.config())[3:]))

    # ---------- Drawing ----------

    def is_slider_down(self):
        return any(slider.isSliderDown() for slider in self._sliders)

    def follow_slider(self):
        self.win.pam4_redraw_all()

    def show_settings_in_controls(self):
        self.win.pam4_sync_ui_from_state()

    def analysis_windows(self):
        win = self.win
        return (
            win.pam4_preset_table, win.pam4_statistical, win.pam4_compare, win.pam4_sweep, win.pam4_tap_map,
            win.pam4_jitter, win.pam4_error_bursts,
        )

    def steps(self):
        return self.win.undo_history.pam4_steps

    def picture(self, config, result):
        win, measured = self.win, result.stages[last_stage(config)]
        win.pam4_t_center_phase, win.pam4_t_center_score = result.t_center_phase, result.t_center_score
        win.pam4_eye_metrics, win.pam4_measured_symbols = measured.eye_metrics, result.measured_symbols
        win.pam4_symbol_errors, win.pam4_bit_errors = measured.symbol_errors, measured.bit_errors
        sent = np.asarray(config.symbols, dtype=float)
        warmup = PAM4_WARMUP_SYMBOLS
        transmitted = measure_pam4_openings(result.tx_wave[SPB // 2::SPB][warmup:], sent[warmup:])["thresholds"]
        limits = {"TX EQ": transmitted, **{stage: found.thresholds for stage, found in result.stages.items()}}
        return Picture(
            config, result, result.t_center_phase, sent, pam4_level_index(sent),
            {stage: sorted(found or NOMINAL_THRESHOLDS) for stage, found in limits.items()},
            result.measured_symbols, measured.symbol_errors,
        )

    def show_in_usual_window(self, result):
        self.win.update_pam4_more_taps(self.win.pam4_rx_stage())

    def draw_waveform(self, result, has_ctle):
        self.win.update_pam4_waveform(result.tx_wave, result.ch_wave, result.ctle_wave if has_ctle else None)
