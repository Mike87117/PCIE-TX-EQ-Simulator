"""
The overview: an NRZ screen that shows the eye after every stage at once, why it closes, and what the receiver gets.

It uses the controls, the settings and the analysis windows of the window that "python main.py --old" starts, and
arranges them in another way. The sampling phase follows the settings by itself.
"""

from dataclasses import replace

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QActionGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from pcie_eq.auto_tune import auto_dfe_taps, auto_receiver, auto_sampling_phase
from pcie_eq.channel_models import LINE_REFLECTION, LOSSY_LINE
from pcie_eq.control_tips import NRZ_TIPS
from pcie_eq.gui.bit_plot import BitPlot
from pcie_eq.gui.constants import BIT_COUNT, EYE_UI, MAX_EYE_TRACES, REALTIME_EYE_TRACES, SPB
from pcie_eq.gui.help_language import english_tip, preferences, set_tip, translate
from pcie_eq.gui.lesson_strip import LessonStrip
from pcie_eq.gui.overview_plots import CauseChart, ContourFinder, OpeningMarks
from pcie_eq.gui.overview_tiles import SettingKnob, StageTile, StepKnob, make_knob_combo, small_button
from pcie_eq.gui.tab_layout import CHANNEL_COLOR
from pcie_eq.gui.theme import ALERT, GOOD, MUTED, TEXT, WORSENED, verdict_style
from pcie_eq.gui.window import PCIeTxEqSimulator
from pcie_eq.help_texts import STAGE_TIPS
from pcie_eq.lessons import EXAMPLES, START, Situation
from pcie_eq.link_result import BETTER, WORSE, LinkHistory, describe_link, last_stage
from pcie_eq.overview_texts import (
    BITS_TIP, BITS_TITLE, CAUSE_TIP, KNOB_TIPS, NARROW_RESULT_TITLES, OFF_TITLE, RESET_TIPS, RESULT_TITLES, SENTENCES,
    STAGES_TIP, TOOLBAR_TIPS, VERDICT_TIP,
)
from pcie_eq.nrz_patterns import RANDOM_PATTERN
from pcie_eq.pipeline import run_simulation
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle
from pcie_eq.result_texts import no_negative_zero, target_name
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, select_phase_centered_trace_starts
from pcie_eq.settings_format import PCIE_REFERENCE
from pcie_eq.stage_eyes import (
    bit_trace, eye_traces, first_shown_bit, is_in_use, measure_stages, pick_range, receiver_waves,
)
from pcie_eq.statistical_eye import DEFAULT_TARGET
from pcie_eq.tx_eq import PCIE_PRESET_DB_TABLE

__all__ = ["OverviewSimulator"]

_LESSON_PREFERENCE = "nrz_lesson"
_TARGET = DEFAULT_TARGET["NRZ"]
_COLORS = {"Channel": CHANNEL_COLOR, "CTLE": (43, 214, 75), "DFE": (92, 195, 255)}
_SPACING = 8
_VERDICT_WIDTH = 176
# The transmitted bits in the first tile.
_SHOWN_BITS = 12
_TX_RANGE = 1.6  # Preshoot goes above full scale. This is enough for every preset.
_HIGHEST_NOISE = 100  # In thousandths. The slider among all settings goes further, where every eye is closed.
_KEYS = {"TX EQ": "tx", "Channel": "channel", "CTLE": "ctle", "DFE": "dfe"}
_STAGES = tuple(_KEYS)
_TX_COLOR, _OFF_COLOR = (235, 238, 242), (110, 117, 127)
# Space above the signal in the large plots, for the names of the colors.
_HEADROOM = 1.22
_REPORT_WAVE_SIZE = 900, 420
_LEFT_PLOTS = "Bit by Bit", "One Bit", "Waveform"
_TILES = (("tx", "TX EQ"), ("channel", "Channel"), ("ctle", "CTLE"), ("dfe", "DFE"))


def _preset_texts():
    texts = [f"P{preset}   {pre:.1f} / {de:.1f} dB" for preset, (pre, de) in sorted(PCIE_PRESET_DB_TABLE.items())]
    texts[4] = "P4   no EQ"
    return ["Custom", *texts]


def _largest(wave):
    return abs(wave[NRZ_WARMUP_SYMBOLS * SPB:]).max()


class _Verdict(QFrame):
    """What comes out of the link, in one word and one number."""

    def __init__(self):
        super().__init__()
        self.setObjectName("verdict")
        self.setFixedWidth(_VERDICT_WIDTH)
        self.word_label, self.name_label, self.value_label, self.change_label, self.needed_label, self.bits_label = (
            QLabel() for _ in range(6)
        )
        self.buttons = QVBoxLayout()
        self.buttons.setSpacing(4)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 8, 11, 9)
        layout.setSpacing(3)
        for label in (
            self.word_label, self.name_label, self.value_label, self.change_label, self.needed_label, self.bits_label,
        ):
            label.setMinimumWidth(1)
            label.setWordWrap(label in (self.change_label, self.needed_label, self.bits_label))
            layout.addWidget(label)
        layout.addStretch()
        layout.addLayout(self.buttons)
        set_tip(self, VERDICT_TIP)

    def show_result(self, stage, text, word, color, needed, wrong_bits):
        """text: The LinkText of the result after stage, the end of the link."""
        self.setStyleSheet(verdict_style("#verdict", color))
        for label, content, shade, size, is_bold in (
            (self.word_label, word, color, 26, True),
            (self.name_label, f"Eye after {stage} at {target_name(_TARGET)}\n(1 wrong bit in 10¹²)", MUTED, None, False),
            (self.value_label, "0" if text.value == "closed" else text.value, TEXT, 20, True),
            (self.change_label, text.change or (text.note if text.value == "closed" else ""), {BETTER: GOOD, WORSE: WORSENED}.get(text.trend, MUTED), None, False),
            (self.needed_label, needed, MUTED, None, False),
            (self.bits_label, wrong_bits, MUTED, None, False),
        ):
            label.setText(no_negative_zero(content))
            style = f"color: {shade};" + (f" font-size: {size}px;" if size else "") + (" font-weight: bold;" if is_bold else "")
            label.setStyleSheet(style)


class _Page(QWidget):
    """It only passes on that the language of the explanations has changed."""

    def __init__(self, window):
        super().__init__()
        self._window = window

    def on_language_changed(self):
        self._window.show_translated_texts()


class OverviewSimulator(PCIeTxEqSimulator):
    """The usual window with the overview on its NRZ tab."""

    def __init__(self):
        self._signal_range = self._eye_range = self._symbols = self._stage_state = self._drawn = None
        self.shown_stage = "Channel"
        super().__init__()
        self.phase_hint.tune = self._best_phase
        self.lesson_strip.go(0)
        self.undo_history.forget_steps()

    # ---------- Layout ----------

    def init_ui(self):
        super().init_ui()
        # The usual arrangement stays alive out of sight, because its controls belong to the settings.
        self._usual_page = QWidget(self)
        self._usual_page.setLayout(self.nrz_tab.layout())
        self._usual_page.hide()
        self._build_tiles()
        self._build_plots()
        self._build_settings_panel()
        self.lesson_strip = LessonStrip()
        self.lesson_strip.started.connect(lambda lesson: self.use_setup(lesson.setup))
        self.lesson_strip.closed.connect(lambda: self.lesson_button.setChecked(False))
        page = _Page(self)
        rows = QVBoxLayout(page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(_SPACING)
        rows.addWidget(self.lesson_strip)
        rows.addLayout(self._tile_row, stretch=6)
        rows.addLayout(self._plot_row, stretch=7)
        layout = QVBoxLayout(self.nrz_tab)
        layout.setContentsMargins(9, 7, 9, 9)
        layout.addWidget(page)

    def _build_tiles(self):
        self.tiles = {}
        self._tile_row = QHBoxLayout()
        self._tile_row.setSpacing(4)
        for key, title in _TILES:
            if self.tiles:
                self._tile_row.addWidget(QLabel("→"))
            tile = StageTile(title, SENTENCES[key], STAGE_TIPS["Sampling / DFE" if key == "dfe" else title])
            self._tile_row.addWidget(tile, stretch=1)
            tile.clicked.connect(lambda stage=title: self.show_stage(stage))
            self.tiles[key] = tile
            if key != "tx":
                tile.add_sample_line()

        tx, channel, ctle, dfe = self.tiles.values()
        row, self.preset_knob = make_knob_combo("Preset", _preset_texts(), NRZ_TIPS["preset"])
        self.preset_knob.currentIndexChanged.connect(self.preset_combo.setCurrentIndex)
        tx.rows.addWidget(row)
        self.tx_text = tx.add_text_row()

        # Only one of the first three is visible. It depends on the channel model.
        self.loss_knob = SettingKnob(
            "Loss", self.channel_menu.loss_row["slider"], lambda _value: f"{self.channel_menu.loss_db:.1f} dB"
        )
        self.alpha_knob = SettingKnob("Alpha", self.slider_alpha["slider"], lambda value: f"{value / 1000:.3f}")
        channel.rows.addWidget(self.loss_knob)
        channel.rows.addWidget(self.alpha_knob)
        self.channel_text = channel.add_text_row()
        self.noise_knob = SettingKnob(
            "Noise", self.slider_noise["slider"], lambda _value: f"{self.noise_rms_current:.3f}", _HIGHEST_NOISE
        )
        channel.rows.addWidget(self.noise_knob)

        self.adc_knob = StepKnob("Adc", KNOB_TIPS["adc"], self.ctle_menu.adc_row["slider"])
        self.adc_knob.moved.connect(self.on_adc_knob)
        self.boost_knob = SettingKnob("Boost", self.slider_ctle["slider"], lambda value: f"{value / 1000:.3f}")
        ctle.rows.addWidget(self.adc_knob)
        ctle.rows.addWidget(self.boost_knob)
        self.ctle_text = ctle.add_text_row()
        self.ctle_auto, self.ctle_off = (small_button(name, KNOB_TIPS[f"ctle_{name.lower()}"]) for name in ("Auto", "Off"))
        self.ctle_auto.clicked.connect(self.on_overview_auto_ctle)
        self.ctle_off.clicked.connect(self.on_ctle_off)

        self.tap_knob = SettingKnob("Tap 1", self.slider_dfe1["slider"], lambda _value: f"{self.dfe_tap1_current:.3f}")
        dfe.rows.addWidget(self.tap_knob)
        self.dfe_text = dfe.add_text_row()
        self.dfe_auto = small_button("Auto", KNOB_TIPS["dfe_auto"], is_checkable=True)
        self.dfe_off = small_button("Off", KNOB_TIPS["dfe_off"])
        self.dfe_auto.clicked.connect(self.on_auto_dfe)
        self.dfe_off.clicked.connect(self.on_dfe_off)

        for tile, buttons in ((ctle, (self.ctle_auto, self.ctle_off)), (dfe, (self.dfe_auto, self.dfe_off))):
            for button in buttons:
                tile.buttons.addWidget(button)
        self.more_buttons = {}
        for tile, stage, name in (
            (tx, "tx", "More"), (channel, "channel", "More"), (channel, "noise", "Noise / Jitter"), (ctle, "ctle", "More"),
            (dfe, "dfe", "More"),
        ):
            button = small_button(name, KNOB_TIPS["noise_more" if stage == "noise" else "more"], is_checkable=True)
            button.clicked.connect(lambda is_shown, stage=stage: self.show_settings_of(stage if is_shown else None))
            tile.buttons.addWidget(button)
            self.more_buttons[stage] = button

    def _build_plots(self):
        self.bit_plot, self.cause_chart = BitPlot(), CauseChart()
        self.bit_plot.marked.connect(self._mark_bit)
        self.bit_plot.resized.connect(self._draw_shown_stage)
        self.opening_marks = OpeningMarks(self.eye_plot)
        self.contour_finder = ContourFinder(self)
        self.contour_finder.found.connect(self.opening_marks.show_contour)
        self.dfe_plot.hide()
        self.eye_sample_line.show()
        self.eye_plot.getAxis("bottom").setTicks([[(0.0, "-1"), (0.5, "-0.5"), (1.0, "0"), (1.5, "0.5"), (2.0, "1")]])
        self.verdict = _Verdict()
        for plot in (self.bit_plot, self.cause_chart, self.eye_plot, self.wave_plot):
            plot.setMinimumSize(200, 150)
        self._plot_row = QHBoxLayout()
        self._plot_row.setSpacing(_SPACING)
        # In a stack, a hidden plot takes no space, not even while a report makes a picture of it.
        self._left_plots = QStackedWidget()
        for plot in (self.bit_plot, self.cause_chart, self.wave_plot):
            self._left_plots.addWidget(plot)
        self._plot_row.addWidget(self._left_plots, stretch=6)
        self._plot_row.addWidget(self.eye_plot, stretch=5)
        self._plot_row.addWidget(self.verdict)
        self.wave_plot.resize(*_REPORT_WAVE_SIZE)

    def _build_settings_panel(self):
        """All settings of one stage, to the right of the plots, so that these stay visible."""
        self.settings_panel = QWidget()
        column = QVBoxLayout(self.settings_panel)
        column.setContentsMargins(0, 0, 0, 0)
        for panel in self.signal_chain.panels.values():
            panel.pin_button.blockSignals(True)
            panel.pin_button.setChecked(False)
            panel.pin_button.hide()
            close = small_button("Close", KNOB_TIPS["close"])
            close.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            close.clicked.connect(lambda: self.show_settings_of(None))
            panel.rows.itemAt(0).layout().addWidget(close)
            column.addWidget(panel)
        self.signal_chain.select("tx")
        for key, panel in self.signal_chain.panels.items():
            panel.setVisible(key == "tx")
        column.addStretch()
        self._plot_row.addWidget(self.settings_panel)
        self.settings_panel.hide()

    def fill_tool_buttons(self):
        """The usual buttons, and a row next to the tabs with what concerns the whole link."""
        super().fill_tool_buttons()
        for name, action in (
            ("channel", self.action_reset_channel), ("receiver", self.action_reset_rx), ("all", self.action_reset_all),
        ):
            set_tip(action, RESET_TIPS[name])
        for combo in self.settings_panel.findChildren(QComboBox):
            # Its longest entry would otherwise make the plots narrow.
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        self.settings_panel.setFixedWidth(max(
            panel.minimumSizeHint().width() for panel in self.signal_chain.panels.values()
        ))
        self.examples_button, self.analyze_button = QPushButton("Examples"), QPushButton("Analyze")
        menu = QMenu(self.examples_button)
        for name, setup in EXAMPLES:
            menu.addAction(name).triggered.connect(lambda _checked, setup=setup: self.use_setup(setup))
        self.examples_button.setMenu(menu)
        menu = QMenu(self.analyze_button)
        menu.setToolTipsVisible(True)
        for actions in (
            (self.action_statistical_eye, self.action_compare_presets, self.action_tap_map, self.action_parameter_sweep),
            (self.action_compare_settings, self.action_compare_rates, self.action_jitter_breakdown, self.action_tdr),
        ):
            menu.addActions(actions)
            menu.addSeparator()
        left_menu, group = menu.addMenu("Left Plot"), QActionGroup(self)
        self.left_plot_actions = {}
        for name, plot in zip(_LEFT_PLOTS, (self.bit_plot, self.cause_chart, self.wave_plot)):
            action = self.left_plot_actions[name] = group.addAction(left_menu.addAction(name))
            action.setCheckable(True)
            action.triggered.connect(lambda _, plot=plot: self._show_left_plot(plot))
        self.left_plot_actions[_LEFT_PLOTS[0]].setChecked(True)
        menu.addAction("What Is Simulated...").triggered.connect(self.on_toggle_nrz_detail)
        self.analyze_button.setMenu(menu)
        self.lesson_button = small_button("Lesson", TOOLBAR_TIPS["Lesson"], is_checkable=True)
        self.lesson_button.toggled.connect(self._on_lesson_toggled)
        self.find_button = QPushButton("Find Best Equalization")
        self.find_button.clicked.connect(self.action_find_best_eq.trigger)
        set_tip(self.find_button, english_tip(self.action_find_best_eq))
        for name, button in (("Examples", self.examples_button), ("Analyze", self.analyze_button)):
            set_tip(button, TOOLBAR_TIPS[name])
        self.toolbar = QWidget()
        row = QHBoxLayout(self.toolbar)
        row.setContentsMargins(0, 0, 0, 3)
        row.setSpacing(6)
        for button in (self.lesson_button, self.examples_button, self.find_button, self.analyze_button, self.btn_reset):
            button.setFixedHeight(24)
            row.addWidget(button)
        self.tabs.setCornerWidget(self.toolbar, Qt.TopRightCorner)
        self.tabs.currentChanged.connect(lambda _index: self.toolbar.setVisible(self.tabs.currentWidget() is self.nrz_tab))
        button = small_button("Statistical Eye", english_tip(self.action_statistical_eye))
        button.clicked.connect(self.action_statistical_eye.trigger)
        self.verdict.buttons.addWidget(button)
        is_shown = preferences().value(_LESSON_PREFERENCE, "shown") != "hidden"
        self.lesson_button.setChecked(is_shown)
        self.lesson_strip.setVisible(is_shown)

    def is_out_of_sight(self, widget):
        """Whether a control belongs to the usual arrangement, and cannot be reached here."""
        return self._usual_page.isAncestorOf(widget)

    def screen_help(self):
        return [("NRZ Screen", [
            ("Stages", STAGES_TIP), *STAGE_TIPS.items(), ("Bit by Bit", BITS_TIP), ("Result", VERDICT_TIP),
            ("Adc", KNOB_TIPS["adc"]), ("CTLE: Auto", KNOB_TIPS["ctle_auto"]), ("CTLE: Off", KNOB_TIPS["ctle_off"]),
            ("DFE: Auto", KNOB_TIPS["dfe_auto"]), ("DFE: Off", KNOB_TIPS["dfe_off"]), ("More", KNOB_TIPS["more"]),
            *((name, TOOLBAR_TIPS[name]) for name in ("Lesson", "Examples", "Analyze")), ("One Bit", CAUSE_TIP),
        ])]

    def _on_lesson_toggled(self, is_shown):
        if is_shown and self.lesson_strip.is_finished:
            self.lesson_strip.go(0)
        self.lesson_strip.setVisible(is_shown)
        preferences().setValue(_LESSON_PREFERENCE, "shown" if is_shown else "hidden")

    def _show_left_plot(self, plot):
        self._left_plots.setCurrentWidget(plot)
        if self.wave_plot.isHidden():
            self.wave_plot.resize(*_REPORT_WAVE_SIZE)
        self._draw_shown_stage()

    def show_settings_of(self, stage):
        """Show all settings of a stage, or none."""
        for key, button in self.more_buttons.items():
            button.setChecked(key == stage)
        if stage is not None:
            self.signal_chain.select(stage)
        self.settings_panel.setVisible(stage is not None)
        if self._drawn is not None:
            self._show_plot_titles()

    def show_translated_texts(self):
        self.lesson_strip.show_text()
        self.cause_chart.show_title()
        self._show_plot_titles()
        self.opening_marks.show_names()
        self._show_ctle_knobs(is_in_use(self.nrz_config())["CTLE"])

    # ---------- Settings ----------

    def use_setup(self, setup):
        """Begin with the settings of an example or a lesson. Undo goes back."""
        with self.ui_sync() as active:
            if not active:
                return
            self.undo_history.begin_step()
            # A difference from settings that the user did not change would only confuse.
            self.link_history = LinkHistory()
            self._stage_state = self._eye_range = None
            self.select_nrz_pattern(RANDOM_PATTERN)
            self.channel_menu.rate_combo.setCurrentText("16 GT/s")
            self._use_line(setup)
            self.apply_preset(setup.preset)
            self.ctle_boost_current = 0.0
            self.ctle_menu.reset()
            if setup.adc_db is not None:
                self.ctle_menu.restore_state((PCIE_REFERENCE, setup.adc_db))
            self._use_taps((0.0, 0.0, 0.0))
            self.phase_hint.remember()
            self.dfe_hint.forget()
            if setup.has_dfe:
                self.dfe_hint.remember()
            self.shown_stage = "DFE" if setup.has_dfe else "CTLE" if setup.adc_db is not None else "Channel"
            self.redraw_all()

    def _use_line(self, setup):
        menu = self.channel_menu
        menu.reset()
        for row, value in (
            (menu.loss_row, setup.loss_db), (menu.strength_row, setup.reflection), (menu.delay_row, setup.delay_ui),
        ):
            row["edit"].setText(f"{value}")
            row["edit"].committed.emit()
        menu.combo.setCurrentText(setup.model)
        self.crosstalk_menu.reset()
        self.channel_alpha_current, self.noise_rms_current = 0.08, setup.noise_rms
        self.jitter_rms_current = self.jitter_dj_current = self.jitter_dcd_current = 0.0

    def _use_taps(self, taps):
        self.dfe_tap1_current, self.dfe_tap2_current, self.dfe_tap3_current = taps

    def follow_automatically(self):
        """Tune again what was chosen by Auto. What the user has set by hand stays."""
        has_auto_phase, has_auto_taps = self.phase_hint.is_auto_result(), self.dfe_hint.is_auto_result()
        config = self.nrz_config()
        if has_auto_phase and has_auto_taps:
            tuned = auto_receiver(config, "DFE")
            self.sampling_phase_current = tuned.sampling_phase
            self._use_taps(tuned.dfe_taps)
        elif has_auto_phase:
            self.sampling_phase_current = round(self._best_phase()[0] * SPB)
        elif has_auto_taps:
            self._use_taps(auto_dfe_taps(config))
        for hint, is_auto in ((self.phase_hint, has_auto_phase), (self.dfe_hint, has_auto_taps)):
            if is_auto:
                hint.remember()

    def _best_phase(self):
        """The phase in UI, as phase_hint has it. Taps that were set by hand do not belong to the phase of the best taps."""
        stage = "DFE" if self.dfe_hint.is_auto_result() else "CTLE"
        return (auto_sampling_phase(self.nrz_config(), stage) / SPB,)

    def nrz_search_config(self):
        """The CTLE of this screen is the reference CTLE, also while it is off."""
        config, menu = self.nrz_config(), self.ctle_menu
        if menu.is_reference or self.ctle_boost_current > 0.0 or self.channel_menu.rate not in REFERENCE_CTLE_RATES:
            return config
        return replace(config, reference_ctle=ReferenceCtle(self.channel_menu.rate, menu.adc_db))

    def nrz_rx_stage(self):
        """The analysis windows measure what the receiver gets."""
        return last_stage(self.nrz_config())

    def load_settings(self, path):
        super().load_settings(path)
        # A file does not say what Auto has chosen. The phase goes on following if it is the automatic one.
        # The taps come first, because the best phase depends on whether they are automatic.
        for hint in (self.dfe_hint, self.phase_hint):
            if any(hint.current()) and hint.tune() == hint.current():
                hint.remember()
        self.full_refresh()
        self.undo_history.mark_saved()

    def on_reset_channel(self):
        with self.ui_sync() as active:
            if not active:
                return
            self._use_line(START)
            self.redraw_all()

    def on_reset_rx(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.ctle_boost_current = 0.0
            self.ctle_menu.reset()
            self._use_taps((0.0, 0.0, 0.0))
            self.dfe_hint.forget()
            self.phase_hint.remember()
            self.redraw_all()

    def on_reset_all(self):
        self.use_setup(START)

    def on_adc_knob(self, position):
        with self.ui_sync() as active:
            if not active:
                return
            if -position > self.ctle_menu.adc_row["slider"].maximum():
                self.ctle_menu.reset()
            else:
                self.ctle_menu.restore_state((PCIE_REFERENCE, -position))
            self._redraw_or_follow_slider()

    def on_overview_auto_ctle(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.ctle_menu.restore_state((PCIE_REFERENCE, self.ctle_menu.adc_db))
        self.on_auto_ctle()

    def on_ctle_off(self):
        with self.ui_sync() as active:
            if not active:
                return
            self.ctle_boost_current = 0.0
            self.ctle_menu.reset()
            self.redraw_all()

    def on_dfe_off(self):
        with self.ui_sync() as active:
            if not active:
                return
            self._use_taps((0.0, 0.0, 0.0))
            self.dfe_hint.forget()
            self.redraw_all()

    def _redraw_or_follow_slider(self):
        if self.is_any_slider_down():
            self.update_nrz_realtime()
        else:
            self.redraw_all()

    # ---------- Drawing ----------

    def update_nrz_realtime(self):
        if self.should_update_realtime_eye():
            self._draw_overview(REALTIME_EYE_TRACES)

    def redraw_all(self):
        self._draw_overview(MAX_EYE_TRACES)

    def _draw_overview(self, trace_count):
        self.follow_automatically()
        self.sync_ui_from_state()
        for window in (
            self.nrz_preset_table, self.nrz_statistical, self.nrz_compare, self.nrz_sweep, self.nrz_tap_map, self.nrz_jitter,
        ):
            window.schedule_update()
        config = self.nrz_config()
        self.channel_menu.update_chart(self.channel_alpha_current, config, config.sampling_phase)
        result = run_simulation(config)
        self.eye_metrics = result.dfe_eye_metrics
        self.after_redraw()
        self.link_history.update(config, _TARGET, self.undo_history.nrz_steps)
        self.update_info(result)
        if self._symbols is not self.symbols:
            self._symbols, self._first_bit = self.symbols, first_shown_bit(self.symbols)
        openings = measure_stages(config, _TARGET, self.link_history.result.opening)
        self._drawn = config, result, {"TX EQ": result.tx_wave, **receiver_waves(result, config)}, openings, trace_count
        self._follow_changed_stage(config)
        self._draw_tiles()
        self._draw_shown_stage()
        self._show_verdict(result)

    def _follow_changed_stage(self, config):
        """
        Show a later stage as soon as it is changed, because the plots would not react otherwise.

        If the shown stage was switched off, show what the receiver now gets.
        """
        used, taps = is_in_use(config), None if self.dfe_hint.is_auto_result() else tuple(config.dfe_taps)
        state = {
            "Channel": (
                config.channel, config.channel_alpha, config.noise_rms, config.jitter_rms, config.jitter_dj, config.jitter_dcd,
                config.crosstalk,
            ),
            "CTLE": used["CTLE"] and (config.ctle_gain, config.reference_ctle), "DFE": used["DFE"] and (True, taps),
        }
        before, self._stage_state = self._stage_state, state
        shown = _STAGES.index(self.shown_stage)
        for stage in reversed(state):
            if before is None or state[stage] == before[stage]:
                continue
            if state[stage] and _STAGES.index(stage) > shown:
                self._select_stage(stage)
                return
            if not state[stage] and stage == self.shown_stage:
                self._select_stage(last_stage(config))
                return

    def _select_stage(self, stage):
        if stage != self.shown_stage:
            self.shown_stage, self._eye_range = stage, None

    def show_stage(self, stage):
        """Show a stage in the large plots. Nothing is calculated again for this."""
        self._select_stage(stage)
        self._eye_range = None  # A second click fits the plots to the signal again.
        self._draw_shown_stage()

    def _draw_tiles(self):
        config, result, waves, openings, trace_count = self._drawn
        units, used = self.units.for_tab(is_pam4=False), is_in_use(config)
        shown = slice(self._first_bit * SPB, (self._first_bit + _SHOWN_BITS) * SPB)
        times = [index / SPB for index in range(_SHOWN_BITS * SPB)]
        tx = self.tiles["tx"]
        tx.reference_curve.setData(times, self.symbols[self._first_bit:self._first_bit + _SHOWN_BITS].repeat(SPB).astype(float))
        end = max(_TX_RANGE, 1.05 * abs(result.tx_wave).max())
        tx.draw(times, result.tx_wave[shown], (0, _SHOWN_BITS), end, "w")
        # The same scale for all receiver stages, so that one sees the signal become smaller.
        self._signal_range = pick_range(max(_largest(waves[stage]) for stage in used), self._signal_range)
        needed = units.limit_level
        for stage, wave in list(waves.items())[1:]:
            tile = self.tiles[stage.lower()]
            traces = eye_traces(wave, config.sampling_phase, SPB, trace_count, has_steps=stage == "DFE" and used["DFE"])
            tile.draw(*traces, (0, EYE_UI), self._signal_range, (*_COLORS[stage], 90) if used[stage] else None)
            if not used[stage]:
                tile.show_result("Off")
                continue
            height = openings[stage].height
            color = ALERT if height <= 0.0 else WORSENED if height < needed else GOOD
            tile.show_result(units.voltage(height) if height > 0.0 else "Closed", color)

    def _draw_shown_stage(self):
        """Draw the two large plots: the shown stage bit by bit, and its eye."""
        config, result, waves, openings, trace_count = self._drawn
        stage, units = self.shown_stage, self.units.for_tab(is_pam4=False)
        wave, is_tx, used = waves[stage], stage == "TX EQ", {"TX EQ": True, **is_in_use(config)}[stage]
        phase = SPB // 2 if is_tx else config.sampling_phase
        color = (*(_TX_COLOR if is_tx else _COLORS[stage] if used else _OFF_COLOR), 90)
        for tile in self.tiles.values():
            tile.set_selected(tile is self.tiles[_KEYS[stage]])
        self._eye_range = pick_range(_HEADROOM * _largest(wave), self._eye_range)

        has_steps = stage == "DFE" and used
        is_density = self.density_eye and used and not has_steps  # The density would join the steps of the DFE.
        self.eye_curve.setVisible(not is_density)
        if is_density:
            starts = select_phase_centered_trace_starts(len(wave), SPB, phase, BIT_COUNT, NRZ_WARMUP_SYMBOLS)
            self.eye_density.show_traces(wave, starts, self._eye_range)
        else:
            self.eye_density.hide()
            self.eye_curve.setPen(color)
            self.eye_curve.setData(*eye_traces(wave, phase, SPB, trace_count, has_steps), connect="finite")
        self.eye_plot.setLabel("bottom", "Time (UI)")
        units.show_on(self.eye_plot)
        self.eye_zoom.show(stage, (0, EYE_UI), (-self._eye_range, self._eye_range), 0, 0)
        has_marked = not self.bit_plot.isHidden()
        self.contour_finder.cancel()
        self.opening_marks.hide_contour()
        if is_tx:
            self.opening_marks.hide_opening(has_marked)
        else:
            # A stage that is off has the eye of the one before it.
            measured = next(name for name in reversed(_STAGES[:_STAGES.index(stage) + 1]) if name in openings)
            self.opening_marks.show_opening(openings[measured], units.limit_level, has_marked)
            self.contour_finder.request(config, measured, _TARGET)

        self._marked_wave = wave, phase, has_steps
        if has_marked:
            reference, name = None, None
            if is_tx:
                reference, name = self.symbols.repeat(SPB).astype(float), "without_eq"
            elif stage == "CTLE" and used:
                reference, name = waves["Channel"], "before_ctle"
            units.show_on(self.bit_plot)
            self.bit_plot.draw(
                wave, color[:3] if not has_steps else _COLORS["CTLE" if is_in_use(config)["CTLE"] else "Channel"], phase, SPB,
                self.symbols, self._first_bit, NRZ_WARMUP_SYMBOLS, self._eye_range, waves["CTLE"] if has_steps else None,
                reference, name,
            )
        elif not self.cause_chart.isHidden():
            self.cause_chart.show_settings(config, _COLORS["CTLE" if is_in_use(config)["CTLE"] else "Channel"], units)
        if not self.is_any_slider_down() or not self.wave_plot.isHidden():  # A report also has this plot.
            self.update_waveform(result.tx_wave, result.ch_wave, result.ctle_wave if is_in_use(config)["CTLE"] else None)
        if not has_marked:
            self.opening_marks.marked.setData([], [])
        self._show_plot_titles()

    def _mark_bit(self, bit):
        """Show the bit that is marked in the left plot also in the eye."""
        wave, phase, has_steps = self._marked_wave
        self.opening_marks.marked.setData(*bit_trace(wave, phase, SPB, bit, has_steps), connect="finite")

    def _show_plot_titles(self):
        is_used = {"TX EQ": True, **is_in_use(self._drawn[0])}[self.shown_stage]
        self.bit_plot.show_title((BITS_TITLE if is_used else OFF_TITLE).format(self.shown_stage))
        # The plots are narrow beside the settings of a stage.
        titles = RESULT_TITLES if self.settings_panel.isHidden() else NARROW_RESULT_TITLES
        self.eye_plot.setTitle(translate(titles[self.shown_stage == "TX EQ"]).format(self.shown_stage))

    def _show_verdict(self, result):
        units, link = self.units.for_tab(is_pam4=False), self.link_history.result
        height, needed = link.opening.height, units.limit_level
        word, color = ("Closed", ALERT) if height <= 0.0 else ("Too small", WORSENED) if height < needed else ("Open", GOOD)
        metrics = result.dfe_eye_metrics
        self.verdict.show_result(
            link.stage, describe_link(link, self.link_history.before, units), word, color,
            f"Needed: {units.voltage(needed)}" if needed > 0.0 else "",
            f"Tried: {len(result.dfe_decisions) - NRZ_WARMUP_SYMBOLS} bits, {metrics['error_count']} wrong",
        )
        ctle, taps = is_in_use(self.nrz_config()), (self.dfe_tap2_current, self.dfe_tap3_current)
        self.preset_knob.blockSignals(True)
        self.preset_knob.setCurrentIndex(self.preset_combo.currentIndex())
        self.preset_knob.blockSignals(False)
        self.tx_text.setText(no_negative_zero(f"C-1 {self.cm1_current:.3f}, C+1 {self.cp1_current:.3f}"))
        self._show_channel_knobs()
        self._show_ctle_knobs(ctle["CTLE"])
        self.tap_knob.follow()
        self.dfe_text.setText(no_negative_zero(f"Tap 2 {taps[0]:.3f}, Tap 3 {taps[1]:.3f}"))
        self.dfe_auto.setChecked(self.dfe_hint.is_auto_result())
        self.dfe_off.setEnabled(ctle["DFE"] or self.dfe_hint.is_auto_result())
        self.lesson_strip.follow(Situation(height, needed, self.current_preset, ctle["CTLE"], ctle["DFE"]))

    def _show_channel_knobs(self):
        has_loss = self.channel_menu.model in (LOSSY_LINE, LINE_REFLECTION)
        has_alpha = not has_loss and self.slider_alpha["slider"].isEnabled()
        for knob, is_shown in ((self.loss_knob, has_loss), (self.alpha_knob, has_alpha)):
            knob.setVisible(is_shown)
            knob.follow()
        self.channel_text.setVisible(not has_loss and not has_alpha)
        self.channel_text.setText(self.channel_menu.describe(self.channel_alpha_current))
        self.noise_knob.follow()

    def _show_ctle_knobs(self, is_on):
        menu = self.ctle_menu
        is_available = self.channel_menu.rate in REFERENCE_CTLE_RATES
        has_adc = menu.is_reference or (is_available and self.ctle_boost_current == 0.0)
        self.adc_knob.setVisible(has_adc)
        self.boost_knob.setVisible(not has_adc)
        source = menu.adc_row["slider"]
        off = -source.maximum() - 1  # One step to the left of the weakest setting.
        self.adc_knob.show_position(
            -menu.adc_db if menu.is_reference else off, (off, -source.minimum()),
            f"{menu.adc_db} dB" if menu.is_reference else "Off",
        )
        self.boost_knob.follow()
        kept = f"Keeps {100 * 10 ** (menu.adc_db / 20):.0f}% of the slow parts" if menu.is_reference else ""
        self.ctle_text.setText(translate(kept))
        self.ctle_auto.setEnabled(is_available)
        self.ctle_off.setEnabled(is_on)
