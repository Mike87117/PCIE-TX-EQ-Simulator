"""The NRZ tab of the overview: two levels, one eye, and a sampling phase that follows the settings by itself."""

import numpy as np

from pcie_eq.auto_tune import auto_dfe_taps, auto_receiver, auto_sampling_phase
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.link_page import Controls, LinkPage, Picture
from pcie_eq.lessons import EXAMPLES, LESSONS, START
from pcie_eq.nrz_patterns import RANDOM_PATTERN
from pcie_eq.overview_texts import NRZ_TEXTS
from pcie_eq.result_texts import target_name
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.tx_eq import PCIE_PRESET_DB_TABLE

__all__ = ["NrzPage"]

_TARGET = DEFAULT_TARGET["NRZ"]


def _preset_texts():
    texts = [f"P{preset}   {pre:.1f} / {de:.1f} dB" for preset, (pre, de) in sorted(PCIE_PRESET_DB_TABLE.items())]
    texts[4] = "P4   no EQ"
    return ["Custom", *texts]


class NrzPage(LinkPage):
    texts, target = NRZ_TEXTS, _TARGET
    lessons, examples, start, lesson_preference = LESSONS, EXAMPLES, START, "nrz_lesson"
    level_names, preset_texts = ("0", "1"), _preset_texts()
    left_plot_names = "Bit by Bit", "One Bit", "Waveform"
    result_name = f"Eye after {{}} at {target_name(_TARGET)}\n(1 wrong bit in 10¹²)"
    settings = {
        "alpha": "channel_alpha_current", "noise": "noise_rms_current", "jitter": "jitter_rms_current",
        "dj": "jitter_dj_current", "dcd": "jitter_dcd_current", "boost": "ctle_boost_current",
    }

    def __init__(self, win):
        win.dfe_plot.hide()  # First, because it also changes the axis of the eye.
        win.eye_sample_line.show()
        super().__init__(win)

    def find_controls(self):
        win = self.win
        return Controls(
            win.preset_combo, win.channel_menu, win.crosstalk_menu, win.ctle_menu, win.slider_alpha, win.slider_noise,
            win.slider_ctle, win.slider_dfe1, win.signal_chain.panels, win.wave_plot, win.eye_plot, win.eye_curve,
            win.eye_density, win.eye_zoom,
            # The present result, how far the link can go, and what only an expert needs.
            analysis_actions=(
                win.action_statistical_eye, win.action_compare_settings, win.action_compare_presets, None,
                win.action_parameter_sweep, win.action_compare_rates, None,
                win.action_tap_map, win.action_jitter_breakdown, win.action_tdr,
            ),
            find_action=win.action_find_best_eq, detail_slot=win.on_toggle_nrz_detail,
        )

    def show_panel(self, stage):
        self.win.signal_chain.select(stage)
        super().show_panel(stage)

    def reset_button(self):
        win, tips = self.win, self.texts.reset_tips
        for name, action in (
            ("channel", win.action_reset_channel), ("receiver", win.action_reset_rx), ("all", win.action_reset_all),
        ):
            set_tip(action, tips[name])
        return win.btn_reset

    # ---------- Settings ----------

    def config(self):
        return self.win.nrz_config()

    def preset(self):
        return self.win.current_preset

    def use_preset(self, number):
        self.win.apply_preset(number)

    def tx_summary(self):
        return f"C-1 {self.win.cm1_current:.3f}, C+1 {self.win.cp1_current:.3f}"

    def taps(self):
        return self.win.dfe_tap1_current, self.win.dfe_tap2_current, self.win.dfe_tap3_current

    def use_taps(self, taps):
        self.win.dfe_tap1_current, self.win.dfe_tap2_current, self.win.dfe_tap3_current = taps

    @property
    def taps_hint(self):
        return self.win.dfe_hint

    def prepare(self):
        self.win.select_nrz_pattern(RANDOM_PATTERN)
        self.controls.channel_menu.rate_combo.setCurrentText("16 GT/s")
        self.win.phase_hint.remember()

    def reset_receiver(self):
        self._change(self._switch_ctle_off, self._switch_dfe_off, self.win.phase_hint.remember)

    def auto_ctle(self):
        self.win.on_auto_ctle()

    def auto_dfe(self):
        self.win.on_auto_dfe()

    def follow_automatically(self):
        phase_hint, taps_hint = self.win.phase_hint, self.taps_hint
        has_auto_phase, has_auto_taps = phase_hint.is_auto_result(), taps_hint.is_auto_result()
        config = self.config()
        if has_auto_phase and has_auto_taps:
            tuned = auto_receiver(config, "DFE")
            self.win.sampling_phase_current = tuned.sampling_phase
            self.use_taps(tuned.dfe_taps)
        elif has_auto_phase:
            self.win.sampling_phase_current = round(self.best_phase()[0] * SPB)
        elif has_auto_taps:
            self.use_taps(auto_dfe_taps(config))
        for hint, is_auto in ((phase_hint, has_auto_phase), (taps_hint, has_auto_taps)):
            if is_auto:
                hint.remember()

    def best_phase(self):
        """The phase in UI, as phase_hint has it. Taps that were set by hand do not belong to the phase of the best taps."""
        stage = "DFE" if self.taps_hint.is_auto_result() else "CTLE"
        return (auto_sampling_phase(self.config(), stage) / SPB,)

    # ---------- Drawing ----------

    def is_slider_down(self):
        return self.win.is_any_slider_down()

    def follow_slider(self):
        self.win.update_nrz_realtime()

    def show_settings_in_controls(self):
        self.win.sync_ui_from_state()

    def analysis_windows(self):
        win = self.win
        return (
            win.nrz_preset_table, win.nrz_statistical, win.nrz_compare, win.nrz_sweep, win.nrz_tap_map, win.nrz_jitter,
        )

    def steps(self):
        return self.win.undo_history.nrz_steps

    def picture(self, config, result):
        self.win.eye_metrics = result.dfe_eye_metrics
        symbols = np.asarray(config.symbols)
        return Picture(
            config, result, config.sampling_phase, symbols.astype(float), (symbols > 0).astype(int),
            dict.fromkeys(("TX EQ", "Channel", "CTLE", "DFE"), (0.0,)),
            len(result.dfe_decisions) - NRZ_WARMUP_SYMBOLS, result.dfe_eye_metrics["error_count"],
        )

    def show_in_usual_window(self, result):
        self.win.link_history = self.link_history
        self.win.update_info(result)

    def draw_waveform(self, result, has_ctle):
        self.win.update_waveform(result.tx_wave, result.ch_wave, result.ctle_wave if has_ctle else None)
