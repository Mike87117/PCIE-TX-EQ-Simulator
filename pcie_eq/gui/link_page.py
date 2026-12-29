"""
The screen of one tab: the eye after every stage at once, why it closes, and what the receiver gets.

NrzPage and Pam4Page have what is different on the two tabs. The settings, their controls and the analysis windows belong
to the window that "python main.py --old" starts. The page arranges them in another way.
"""

from dataclasses import dataclass

from PyQt5.QtWidgets import (
    QActionGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from pcie_eq.channel_models import LINE_REFLECTION, LOSSY_LINE
from pcie_eq.gui.bit_plot import BitPlot
from pcie_eq.gui.constants import BIT_COUNT, EYE_UI, MAX_EYE_TRACES, SPB
from pcie_eq.gui.help_language import english_tip, preferences, set_tip, translate
from pcie_eq.gui.lesson_strip import LessonStrip
from pcie_eq.gui.overview_plots import CauseChart, ContourFinder, OpeningMarks, PlotNames
from pcie_eq.gui.overview_tiles import SettingKnob, StageTile, StepKnob, make_knob_combo, small_button
from pcie_eq.gui.tab_layout import CHANNEL_COLOR
from pcie_eq.gui.theme import ALERT, GOOD, MUTED, TEXT, WORSENED, verdict_style
from pcie_eq.lessons import Situation
from pcie_eq.link_result import BETTER, WORSE, LinkHistory, describe_link, last_stage
from pcie_eq.overview_texts import KNOB_TIPS, OFF_TITLE, STAGES_TIP, TOOLBAR_TIPS
from pcie_eq.pipeline import run_simulation
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES
from pcie_eq.result_texts import no_negative_zero
from pcie_eq.sampling import NRZ_WARMUP_SYMBOLS, select_phase_centered_trace_starts
from pcie_eq.settings_format import PCIE_REFERENCE
from pcie_eq.stage_eyes import (
    bit_trace, eye_traces, first_shown_bit, is_in_use, measure_stages, pick_range, receiver_waves,
)

__all__ = ["Controls", "LinkPage", "Picture"]

_COLORS = {"Channel": CHANNEL_COLOR, "CTLE": (43, 214, 75), "DFE": (92, 195, 255)}
_SPACING = 8
_VERDICT_WIDTH = 176
# The transmitted symbols in the first tile.
_SHOWN_BITS = 12
_TX_RANGE = 1.6  # Preshoot goes above full scale. This is enough for every preset.
_HIGHEST_NOISE = 100  # In thousandths. The slider among all settings goes further, where every eye is closed.
_KEYS = {"TX EQ": "tx", "Channel": "channel", "CTLE": "ctle", "DFE": "dfe"}
_STAGES = tuple(_KEYS)
_TX_COLOR, _OFF_COLOR = (235, 238, 242), (110, 117, 127)
_HEADROOM = 1.05  # Space above the signal in the large plots.
_DENSITY_COLOR = (60, 140, 255)  # Of most of the traces in the Density Eye.
_REPORT_WAVE_SIZE = 900, 420


def _largest(wave):
    return abs(wave[NRZ_WARMUP_SYMBOLS * SPB:]).max()  # Both simulations have the same warm-up.


@dataclass(frozen=True)
class Controls:
    """The controls of the usual window that a page uses. The sliders are rows of make_slider()."""
    preset_combo: QComboBox
    channel_menu: QWidget
    crosstalk_menu: QWidget
    ctle_menu: QWidget
    alpha: dict
    noise: dict
    boost: dict
    tap1: dict
    panels: dict  # All settings of each stage: "tx", "channel", "noise", "ctle" and "dfe".
    wave_plot: QWidget
    eye_plot: QWidget
    eye_curve: object
    eye_density: object
    eye_zoom: object
    # Of the menus next to the tabs. None is a line between two groups.
    analysis_actions: tuple
    find_action: object
    detail_slot: object


@dataclass(frozen=True)
class Picture:
    """What a simulation gave, as the plots need it."""
    config: object
    result: object
    phase: int
    sent: object  # The transmitted level of each symbol, without equalization.
    numbers: object  # The same as a number, from 0 for the lowest level.
    thresholds: dict  # {stage: the limits between the levels}, also for "TX EQ".
    measured: int
    wrong: int


class _Verdict(QFrame):
    """What comes out of the link, in one word and one number."""

    def __init__(self, tip):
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
        set_tip(self, tip)

    def show_result(self, name, text, word, color, needed, wrong_bits):
        """name: What was measured. text: The LinkText of the result."""
        self.setStyleSheet(verdict_style("#verdict", color))
        for label, content, shade, size, is_bold in (
            (self.word_label, word, color, 26, True),
            (self.name_label, name, MUTED, None, False),
            (self.value_label, "0" if text.value == "closed" else text.value, TEXT, 20, True),
            (
                # The error rate says why an eye is closed, although no symbol of the short simulation is wrong.
                self.change_label, "\n".join(filter(None, (text.change, text.note if text.value == "closed" else ""))),
                {BETTER: GOOD, WORSE: WORSENED}.get(text.trend, MUTED), None, False,
            ),
            (self.needed_label, needed, MUTED, None, False),
            (self.bits_label, wrong_bits, MUTED, None, False),
        ):
            label.setText(no_negative_zero(content))
            style = f"color: {shade};" + (f" font-size: {size}px;" if size else "") + (" font-weight: bold;" if is_bold else "")
            label.setStyleSheet(style)


class LinkPage(QWidget):
    """
    A screen with the four stages, two large plots and the result.

    A subclass has the settings, their names, and how they are simulated. win is the window that they belong to.
    """

    # The subclasses set these.
    is_pam4 = False
    texts = target = lessons = examples = start = lesson_preference = None
    level_names = preset_texts = left_plot_names = ()
    result_name = ""  # What the panel of the result says about the number.
    # {name: attribute of the window}
    settings = {}

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.controls = self.find_controls()
        self.link_history = LinkHistory()
        self.shown_stage = "Channel"
        self._state_without_lesson = None
        self._signal_range = self._eye_range = self._first_bit = self._symbols = self._stage_state = self._drawn = None
        self._build_tiles()
        self._build_plots()
        self._build_settings_panel()
        self.lesson_strip = LessonStrip(self.lessons)
        self.lesson_strip.started.connect(lambda lesson: self.use_setup(lesson.setup))
        self.lesson_strip.closed.connect(lambda: self.lesson_button.setChecked(False))
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(_SPACING)
        rows.addWidget(self.lesson_strip)
        rows.addLayout(self._tile_row, stretch=6)
        rows.addLayout(self._plot_row, stretch=7)

    # ---------- What the subclasses have ----------

    def find_controls(self):
        """Return the Controls."""
        raise NotImplementedError

    def config(self):
        raise NotImplementedError

    def picture(self, config, result):
        """Return the Picture of a simulation, and keep in the window what other parts of it need."""
        raise NotImplementedError

    def taps(self):
        raise NotImplementedError

    def use_taps(self, taps):
        raise NotImplementedError

    def use_preset(self, number):
        raise NotImplementedError

    def preset(self):
        """The name of the present preset."""
        raise NotImplementedError

    def tx_summary(self):
        """The transmitter taps as text."""
        raise NotImplementedError

    def prepare(self):
        """Set what the examples and lessons do not mention: the data, the data rate, and how the phase is chosen."""
        raise NotImplementedError

    def follow_automatically(self):
        """Tune again what was chosen by Auto. What the user has set by hand stays."""
        raise NotImplementedError

    def show_settings_in_controls(self):
        raise NotImplementedError

    def analysis_windows(self):
        """The windows that show the present settings."""
        raise NotImplementedError

    def steps(self):
        """How many steps have changed this tab."""
        raise NotImplementedError

    def draw_waveform(self, result, has_ctle):
        raise NotImplementedError

    def show_in_usual_window(self, result):
        """Bring the texts up to date that belong to the usual window."""
        raise NotImplementedError

    def auto_ctle(self):
        raise NotImplementedError

    def auto_dfe(self):
        raise NotImplementedError

    def is_slider_down(self):
        raise NotImplementedError

    def follow_slider(self):
        """Draw while a slider moves."""
        raise NotImplementedError

    @property
    def taps_hint(self):
        """Remembers whether the taps were chosen by Auto. It is made after the page."""
        raise NotImplementedError

    def setting(self, name):
        return getattr(self.win, self.settings[name])

    def set_setting(self, name, value):
        setattr(self.win, self.settings[name], value)

    def _units(self):
        return self.win.units.for_tab(self.is_pam4)

    # ---------- Layout ----------

    def _build_tiles(self):
        controls, menu = self.controls, self.controls.channel_menu
        self.tiles = {}
        self._tile_row = QHBoxLayout()
        self._tile_row.setSpacing(4)
        for title, key in _KEYS.items():
            if self.tiles:
                self._tile_row.addWidget(QLabel("→"))
            tile = StageTile(title, self.texts.sentences[key], self.texts.tile_tips[key])
            self._tile_row.addWidget(tile, stretch=1)
            tile.clicked.connect(lambda stage=title: self.show_stage(stage))
            self.tiles[key] = tile
            if key != "tx":
                tile.add_sample_line()

        tx, channel, ctle, dfe = self.tiles.values()
        row, self.preset_knob = make_knob_combo("Preset", self.preset_texts, english_tip(controls.preset_combo))
        self.preset_knob.currentIndexChanged.connect(controls.preset_combo.setCurrentIndex)
        tx.rows.addWidget(row)
        self.tx_text = tx.add_text_row()

        # Only one of the first three is visible. It depends on the channel model.
        self.loss_knob = SettingKnob("Loss", menu.loss_row["slider"], lambda _value: f"{menu.loss_db:.1f} dB")
        self.alpha_knob = SettingKnob("Alpha", controls.alpha["slider"], lambda value: f"{value / 1000:.3f}")
        channel.rows.addWidget(self.loss_knob)
        channel.rows.addWidget(self.alpha_knob)
        self.loss_text = channel.add_text_row()
        self.channel_text = channel.add_text_row()
        self.noise_knob = SettingKnob(
            "Noise", controls.noise["slider"], lambda _value: f"{self.setting('noise'):.3f}", _HIGHEST_NOISE
        )
        channel.rows.addWidget(self.noise_knob)

        self.adc_knob = StepKnob("Adc", KNOB_TIPS["adc"], controls.ctle_menu.adc_row["slider"])
        self.adc_knob.moved.connect(self.on_adc_knob)
        self.boost_knob = SettingKnob("Boost", controls.boost["slider"], lambda value: f"{value / 1000:.3f}")
        ctle.rows.addWidget(self.adc_knob)
        ctle.rows.addWidget(self.boost_knob)
        self.ctle_text = ctle.add_text_row()
        self.ctle_auto, self.ctle_off = (small_button(name, KNOB_TIPS[f"ctle_{name.lower()}"]) for name in ("Auto", "Off"))
        self.ctle_auto.clicked.connect(self.on_auto_ctle)
        self.ctle_off.clicked.connect(self.on_ctle_off)

        self.tap_knob = SettingKnob("Tap 1", controls.tap1["slider"], lambda _value: f"{self.taps()[0]:.3f}")
        dfe.rows.addWidget(self.tap_knob)
        self.dfe_text = dfe.add_text_row()
        self.dfe_auto = small_button("Auto", KNOB_TIPS["dfe_auto"], is_checkable=True)
        self.dfe_off = small_button("Off", KNOB_TIPS["dfe_off"])
        self.dfe_auto.clicked.connect(self.auto_dfe)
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
        eye_plot, wave_plot = self.controls.eye_plot, self.controls.wave_plot
        self.bit_plot, self.cause_chart = BitPlot(self.texts, self.level_names), CauseChart(self.texts)
        self.bit_plot.marked.connect(self._mark_bit)
        self.bit_plot.resized.connect(self._draw_shown_stage)
        self.opening_marks = OpeningMarks(eye_plot, self.texts.plot_names)
        PlotNames.align(self.opening_marks.names, self.bit_plot.names, self.cause_chart.names)
        self.contour_finder = ContourFinder(self)
        self.contour_finder.found.connect(self.opening_marks.show_contour)
        eye_plot.getAxis("bottom").setTicks([[(0.0, "-1"), (0.5, "-0.5"), (1.0, "0"), (1.5, "0.5"), (2.0, "1")]])
        self.verdict = _Verdict(self.texts.verdict_tip)
        for plot in (self.bit_plot, self.cause_chart, eye_plot, wave_plot):
            plot.setMinimumSize(200, 150)
        self._plot_row = QHBoxLayout()
        self._plot_row.setSpacing(_SPACING)
        # In a stack, a hidden plot takes no space, not even while a report makes a picture of it.
        self._left_plots = QStackedWidget()
        for plot in (self.bit_plot, self.cause_chart, wave_plot):
            self._left_plots.addWidget(plot)
        self._plot_row.addWidget(self._left_plots, stretch=6)
        self._plot_row.addWidget(eye_plot, stretch=5)
        self._plot_row.addWidget(self.verdict)
        wave_plot.resize(*_REPORT_WAVE_SIZE)

    def _build_settings_panel(self):
        """All settings of one stage, to the right of the plots, so that these stay visible."""
        self.settings_panel = QWidget()
        column = QVBoxLayout(self.settings_panel)
        column.setContentsMargins(0, 0, 0, 0)
        for panel in self.controls.panels.values():
            panel.pin_button.blockSignals(True)
            panel.pin_button.setChecked(False)
            panel.pin_button.hide()
            close = small_button("Close", KNOB_TIPS["close"])
            close.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            close.clicked.connect(lambda: self.show_settings_of(None))
            panel.rows.itemAt(0).layout().addWidget(close)
            column.addWidget(panel)
        column.addStretch()
        self._plot_row.addWidget(self.settings_panel)
        self.show_panel("tx")
        self.settings_panel.hide()

    def show_panel(self, stage):
        for key, panel in self.controls.panels.items():
            panel.setVisible(key == stage)

    def build_toolbar(self):
        """Return the row next to the tabs, with what concerns the whole link. Call this when all controls exist."""
        for combo in self.settings_panel.findChildren(QComboBox):
            # Its longest entry would otherwise make the plots narrow.
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        self.settings_panel.setFixedWidth(max(panel.minimumSizeHint().width() for panel in self.controls.panels.values()))
        self.examples_button, self.analyze_button = QPushButton("Examples"), QPushButton("Analyze")
        menu = QMenu(self.examples_button)
        for name, setup in self.examples:
            menu.addAction(name).triggered.connect(lambda _checked, setup=setup: self.use_example(setup))
        self.examples_button.setMenu(menu)
        menu = QMenu(self.analyze_button)
        menu.setToolTipsVisible(True)
        for action in self.controls.analysis_actions:
            if action is None:
                menu.addSeparator()
            else:
                menu.addAction(action)
        menu.addSeparator()
        left_menu, group = menu.addMenu("Left Plot"), QActionGroup(self)
        self.left_plot_actions = {}
        for name, plot in zip(self.left_plot_names, (self.bit_plot, self.cause_chart, self.controls.wave_plot)):
            action = self.left_plot_actions[name] = group.addAction(left_menu.addAction(name))
            action.setCheckable(True)
            action.triggered.connect(lambda _, plot=plot: self._show_left_plot(plot))
        self.left_plot_actions[self.left_plot_names[0]].setChecked(True)
        menu.addAction("What Is Simulated...").triggered.connect(self.controls.detail_slot)
        self.analyze_button.setMenu(menu)
        self.lesson_button = small_button("Lesson", TOOLBAR_TIPS["Lesson"], is_checkable=True)
        self.find_button = QPushButton("Find Best Equalization")
        self.find_button.clicked.connect(self.controls.find_action.trigger)
        set_tip(self.find_button, english_tip(self.controls.find_action))
        for name, button in (("Examples", self.examples_button), ("Analyze", self.analyze_button)):
            set_tip(button, TOOLBAR_TIPS[name])
        toolbar = QWidget()
        row = QHBoxLayout(toolbar)
        row.setContentsMargins(0, 0, 0, 3)
        row.setSpacing(6)
        row.addStretch()
        for button in (self.lesson_button, self.examples_button, self.find_button, self.analyze_button, self.reset_button()):
            button.setFixedHeight(24)
            row.addWidget(button)
        statistical_eye = next(action for action in self.controls.analysis_actions if action is not None)
        button = small_button("Statistical Eye", english_tip(statistical_eye))
        button.clicked.connect(statistical_eye.trigger)
        self.verdict.buttons.addWidget(button)
        is_shown = preferences().value(self.lesson_preference, "shown") != "hidden"
        self.lesson_button.setChecked(is_shown)
        self.lesson_button.toggled.connect(self._on_lesson_toggled)
        self.lesson_strip.setVisible(is_shown)
        return toolbar

    def reset_button(self):
        raise NotImplementedError

    def help_entries(self):
        """Return (name, English explanation) of what is only on this screen."""
        texts, tips = self.texts, self.texts.tile_tips
        return [
            ("Stages", STAGES_TIP), *((title, tips[key]) for title, key in _KEYS.items()),
            (self.left_plot_names[0], texts.bits_tip), ("Result", texts.verdict_tip),
            ("Adc", KNOB_TIPS["adc"]), ("CTLE: Auto", KNOB_TIPS["ctle_auto"]), ("CTLE: Off", KNOB_TIPS["ctle_off"]),
            ("DFE: Auto", KNOB_TIPS["dfe_auto"]), ("DFE: Off", KNOB_TIPS["dfe_off"]), ("More", KNOB_TIPS["more"]),
            *((name, TOOLBAR_TIPS[name]) for name in ("Lesson", "Examples", "Analyze")),
            (self.left_plot_names[1], texts.cause_tip),
        ]

    def on_language_changed(self):
        self.lesson_strip.show_text()
        self.cause_chart.show_title()
        self._show_plot_titles()
        self.opening_marks.show_names()
        self._show_ctle_knobs(is_in_use(self.config())["CTLE"])
        self._show_channel_knobs()

    def _on_lesson_toggled(self, is_shown):
        """The user shows or hides the lesson."""
        strip, history = self.lesson_strip, self.win.undo_history
        if not is_shown:
            self._state_without_lesson = history.current_state()
        elif strip.is_finished:
            strip.go(0)
        elif strip.is_paused or history.has_changed_tab(self._state_without_lesson, self.is_pam4):
            strip.go(strip.index)  # Its task does not fit to other settings.
        strip.setVisible(is_shown)
        history.update_lessons()
        preferences().setValue(self.lesson_preference, "shown" if is_shown else "hidden")

    def show_lesson(self, is_shown):
        """Show or hide the lesson only for now. This is not the choice of the user, which is kept for the next start."""
        self.lesson_button.blockSignals(True)
        self.lesson_button.setChecked(is_shown)
        self.lesson_button.blockSignals(False)
        self.lesson_strip.setVisible(is_shown)

    def lesson_state(self):
        return *self.lesson_strip.state(), self.lesson_button.isChecked()

    def restore_lesson(self, state):
        """Go back to a lesson_state(). What an example or a file has hidden comes back, but not what the user has hidden."""
        strip, (*lesson, was_shown) = self.lesson_strip, state
        was_paused = strip.is_paused
        strip.restore(lesson)
        if strip.is_paused:
            self.show_lesson(False)
        elif was_paused:
            self.show_lesson(was_shown)

    def _show_left_plot(self, plot):
        self._left_plots.setCurrentWidget(plot)
        if self.controls.wave_plot.isHidden():
            self.controls.wave_plot.resize(*_REPORT_WAVE_SIZE)
        self._draw_shown_stage()

    def show_settings_of(self, stage):
        """Show all settings of a stage, or none."""
        for key, button in self.more_buttons.items():
            button.setChecked(key == stage)
        if stage is not None:
            self.show_panel(stage)
        self.settings_panel.setVisible(stage is not None)
        if self._drawn is not None:
            self._show_plot_titles()

    # ---------- Settings ----------

    def use_example(self, setup):
        """Begin with an example. The lesson is about other settings, so it makes room."""
        self.lesson_strip.is_paused = True  # Before the settings change, because they must not fulfill its task.
        self.use_setup(setup)
        self.show_lesson(False)

    def forget_last_change(self):
        """The next result is not compared with the one before."""
        self.link_history = LinkHistory()

    def use_setup(self, setup):
        """Begin with the settings of an example or a lesson. Undo goes back."""
        with self.win.ui_sync() as active:
            if not active:
                return
            self.win.undo_history.begin_step()
            # A difference from settings that the user did not change would only confuse.
            self.link_history = LinkHistory()
            self._stage_state = self._eye_range = None
            self.prepare()
            self._use_line(setup)
            self.use_preset(setup.preset)
            self._switch_ctle_off()
            if setup.adc_db is not None:
                self.controls.ctle_menu.restore_state((PCIE_REFERENCE, setup.adc_db))
            self._switch_dfe_off()
            if setup.has_dfe:
                self.taps_hint.remember()
            self.shown_stage = "DFE" if setup.has_dfe else "CTLE" if setup.adc_db is not None else "Channel"
            self.redraw()

    def _use_line(self, setup):
        menu = self.controls.channel_menu
        menu.reset()
        for row, value in (
            (menu.loss_row, setup.loss_db), (menu.strength_row, setup.reflection), (menu.delay_row, setup.delay_ui),
        ):
            row["edit"].setText(f"{value}")
            row["edit"].committed.emit()
        if setup.cascade is not None:
            menu.set_cascade(setup.cascade)
        menu.combo.setCurrentText(setup.model)
        self.controls.crosstalk_menu.reset()
        self.set_setting("alpha", 0.08)
        self.set_setting("noise", setup.noise_rms)
        for name, value in (("jitter", setup.jitter_rms), ("dj", setup.dj), ("dcd", setup.dcd)):
            self.set_setting(name, value)

    def _switch_ctle_off(self):
        self.set_setting("boost", 0.0)
        self.controls.ctle_menu.reset()

    def _switch_dfe_off(self):
        self.use_taps((0.0, 0.0, 0.0))
        self.taps_hint.forget()

    def _change(self, *changes):
        """Do something to the settings, and draw the result."""
        with self.win.ui_sync() as active:
            if not active:
                return
            for change in changes:
                change()
            self.redraw()

    def reset_channel(self):
        self._change(lambda: self._use_line(self.start))

    def reset_receiver(self):
        self._change(self._switch_ctle_off, self._switch_dfe_off)

    def reset_all(self):
        self.use_setup(self.start)

    def on_ctle_off(self):
        self._change(self._switch_ctle_off)

    def on_dfe_off(self):
        self._change(self._switch_dfe_off)

    def on_adc_knob(self, position):
        with self.win.ui_sync() as active:
            if not active:
                return
            menu = self.controls.ctle_menu
            if -position > menu.adc_row["slider"].maximum():
                self._switch_ctle_off()
            else:
                menu.restore_state((PCIE_REFERENCE, -position))
            if self.is_slider_down():
                self.follow_slider()
            else:
                self.redraw()

    def on_auto_ctle(self):
        with self.win.ui_sync() as active:
            if not active:
                return
            menu = self.controls.ctle_menu
            menu.restore_state((PCIE_REFERENCE, menu.adc_db))
        self.auto_ctle()

    # ---------- Drawing ----------

    def redraw(self, trace_count=MAX_EYE_TRACES):
        self.follow_automatically()
        self.show_settings_in_controls()
        for window in self.analysis_windows():
            window.schedule_update()
        config = self.config()
        result = run_simulation(config)
        picture = self.picture(config, result)
        self.controls.channel_menu.update_chart(self.setting("alpha"), config, picture.phase)
        self.win.after_redraw()
        self.link_history.update(config, self.target, self.steps(), picture.phase)
        self.show_in_usual_window(result)
        if self._symbols is not config.symbols:
            self._symbols, self._first_bit = config.symbols, first_shown_bit(config.symbols)
        openings = measure_stages(config, self.target, self.link_history.result.openings, picture.phase)
        waves = {"TX EQ": result.tx_wave, **receiver_waves(result, config, picture.phase)}
        self._drawn = picture, waves, openings, trace_count
        self._follow_changed_stage(config)
        self._draw_tiles()
        self._draw_shown_stage()
        self._show_verdict()

    def _follow_changed_stage(self, config):
        """
        Show a later stage as soon as it is changed, because the plots would not react otherwise.

        If the shown stage was switched off, show what the receiver now gets.
        """
        used, taps = is_in_use(config), None if self.taps_hint.is_auto_result() else tuple(config.dfe_taps)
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
        picture, waves, openings, trace_count = self._drawn
        config, tx_wave = picture.config, waves["TX EQ"]
        units, used = self._units(), is_in_use(config)
        shown = slice(self._first_bit * SPB, (self._first_bit + _SHOWN_BITS) * SPB)
        times = [index / SPB for index in range(_SHOWN_BITS * SPB)]
        tx = self.tiles["tx"]
        tx.reference_curve.setData(times, picture.sent[self._first_bit:self._first_bit + _SHOWN_BITS].repeat(SPB))
        end = max(_TX_RANGE, 1.05 * abs(tx_wave).max())
        tx.draw(times, tx_wave[shown], (0, _SHOWN_BITS), end, "w")
        # The same scale for all receiver stages, so that one sees the signal become smaller.
        self._signal_range = pick_range(max(_largest(waves[stage]) for stage in used), self._signal_range)
        needed = units.limit_level
        for stage, wave in list(waves.items())[1:]:
            tile = self.tiles[stage.lower()]
            traces = eye_traces(wave, picture.phase, SPB, trace_count, has_steps=stage == "DFE" and used["DFE"])
            tile.draw(*traces, (0, EYE_UI), self._signal_range, (*_COLORS[stage], 90) if used[stage] else None)
            if not used[stage]:
                tile.show_result("Off")
                continue
            height = min(opening.height for opening in openings[stage])
            color = ALERT if height <= 0.0 else WORSENED if height < needed else GOOD
            tile.show_result(units.voltage(height) if height > 0.0 else "Closed", color)

    def _draw_shown_stage(self):
        """Draw the two large plots: the shown stage bit by bit, and its eye."""
        picture, waves, openings, trace_count = self._drawn
        config, controls, eye_plot = picture.config, self.controls, self.controls.eye_plot
        stage, units = self.shown_stage, self._units()
        wave, is_tx, used = waves[stage], stage == "TX EQ", {"TX EQ": True, **is_in_use(config)}[stage]
        phase = SPB // 2 if is_tx else picture.phase
        color = (*(_TX_COLOR if is_tx else _COLORS[stage] if used else _OFF_COLOR), 90)
        for tile in self.tiles.values():
            tile.set_selected(tile is self.tiles[_KEYS[stage]])
        self._eye_range = pick_range(_HEADROOM * _largest(wave), self._eye_range)

        has_steps = stage == "DFE" and used
        is_density = self.win.density_eye and used and not has_steps  # The density would join the steps of the DFE.
        controls.eye_curve.setVisible(not is_density)
        if is_density:
            starts = select_phase_centered_trace_starts(len(wave), SPB, phase, BIT_COUNT, NRZ_WARMUP_SYMBOLS)
            controls.eye_density.show_traces(wave, starts, self._eye_range)
        else:
            controls.eye_density.hide()
            controls.eye_curve.setPen(color)
            # The large eye shows every bit that was tried, but fewer of them while a slider moves.
            count = BIT_COUNT if trace_count == MAX_EYE_TRACES else trace_count
            controls.eye_curve.setData(*eye_traces(wave, phase, SPB, count, has_steps), connect="finite")
        eye_plot.setLabel("bottom", "Time (UI)")
        units.show_on(eye_plot)
        controls.eye_zoom.show(stage, (0, EYE_UI), (-self._eye_range, self._eye_range), 0, 0)
        has_marked = not self.bit_plot.isHidden()
        self.contour_finder.cancel()
        self.opening_marks.hide_contour()
        if is_tx:
            self.opening_marks.hide_opening(has_marked)
        else:
            shown_rate = 1 / (picture.measured or BIT_COUNT)  # Nothing is measured without all levels in the data.
            # A stage that is off has the eye of the one before it.
            measured = next(name for name in reversed(_STAGES[:_STAGES.index(stage) + 1]) if name in openings)
            self.opening_marks.show_openings(
                openings[measured], units.limit_level, has_marked, _DENSITY_COLOR if is_density else color[:3], shown_rate,
            )
            self.contour_finder.request(config, measured, self.target, picture.phase, shown_rate)

        self._marked_wave = wave, phase, has_steps
        if has_marked:
            reference, name = None, None
            if is_tx:
                reference, name = picture.sent.repeat(SPB), "without_eq"
            elif stage == "CTLE" and used:
                reference, name = waves["Channel"], "before_ctle"
            units.show_on(self.bit_plot)
            self.bit_plot.draw(
                wave, color[:3] if not has_steps else _COLORS["CTLE" if is_in_use(config)["CTLE"] else "Channel"], phase, SPB,
                picture.numbers, picture.thresholds[stage], self._first_bit, NRZ_WARMUP_SYMBOLS, self._eye_range,
                waves["CTLE"] if has_steps else None, reference, name,
            )
        elif not self.cause_chart.isHidden():
            self.cause_chart.show_settings(
                config, picture.phase, _COLORS["CTLE" if is_in_use(config)["CTLE"] else "Channel"], units,
            )
        if not self.is_slider_down() or not controls.wave_plot.isHidden():  # A report also has this plot.
            self.draw_waveform(picture.result, is_in_use(config)["CTLE"])
        if not has_marked:
            self.opening_marks.marked.setData([], [])
        self._show_plot_titles()

    def _mark_bit(self, bit):
        """Show the bit that is marked in the left plot also in the eye."""
        wave, phase, has_steps = self._marked_wave
        self.opening_marks.marked.setData(*bit_trace(wave, phase, SPB, bit, has_steps), connect="finite")

    def _show_plot_titles(self):
        is_used = {"TX EQ": True, **is_in_use(self._drawn[0].config)}[self.shown_stage]
        self.bit_plot.show_title((self.texts.bits_title if is_used else OFF_TITLE).format(self.shown_stage))
        # The plots are narrow beside the settings of a stage.
        titles = self.texts.result_titles if self.settings_panel.isHidden() else self.texts.narrow_titles
        self.controls.eye_plot.setTitle(translate(titles[self.shown_stage == "TX EQ"]).format(self.shown_stage))

    def _show_verdict(self):
        picture, units, link = self._drawn[0], self._units(), self.link_history.result
        height, needed = link.opening.height, units.limit_level
        word, color = ("Closed", ALERT) if height <= 0.0 else ("Too small", WORSENED) if height < needed else ("Open", GOOD)
        self.verdict.show_result(
            self.result_name.format(link.stage), describe_link(link, self.link_history.before, units), word, color,
            f"Needed: {units.voltage(needed)}" if needed > 0.0 else "",
            f"Tried: {picture.measured} {self.texts.symbol.lower()}s, {picture.wrong} wrong",
        )
        used, taps = is_in_use(picture.config), self.taps()
        self.preset_knob.blockSignals(True)
        self.preset_knob.setCurrentIndex(self.controls.preset_combo.currentIndex())
        self.preset_knob.blockSignals(False)
        self.tx_text.setText(no_negative_zero(self.tx_summary()))
        self._show_channel_knobs()
        self._show_ctle_knobs(used["CTLE"])
        self.tap_knob.follow()
        others = f", {len(taps) - 3} more" if len(taps) > 3 else ""
        self.dfe_text.setText(no_negative_zero(f"Tap 2 {taps[1]:.3f}, Tap 3 {taps[2]:.3f}{others}"))
        self.dfe_auto.setChecked(self.taps_hint.is_auto_result())
        self.dfe_off.setEnabled(used["DFE"] or self.taps_hint.is_auto_result())
        if self.lesson_button.isChecked():
            if self.lesson_strip.follow(Situation(height, needed, self.preset(), used["CTLE"], used["DFE"])):
                self.win.undo_history.update_lessons()

    def _show_channel_knobs(self):
        menu = self.controls.channel_menu
        has_loss = menu.model in (LOSSY_LINE, LINE_REFLECTION)
        has_alpha = not has_loss and self.controls.alpha["slider"].isEnabled()
        for knob, is_shown in ((self.loss_knob, has_loss), (self.alpha_knob, has_alpha)):
            knob.setVisible(is_shown)
            knob.follow()
        has_reflection = menu.model == LINE_REFLECTION
        loss, delay = menu.line_now()
        self.channel_text.setVisible(has_reflection or not has_loss and not has_alpha)
        self.channel_text.setText(
            f"Reflection {menu.strength:.3g} after {delay:.3g} UI" if has_reflection else menu.describe(self.setting("alpha"))
        )
        # The knob has the loss at the data rate of the kept line, which is not the loss of the present signal.
        self.loss_text.setVisible(has_loss and menu.line_rate != menu.rate)
        self.loss_text.setText(translate(f"At {menu.rate}: {loss:.1f} dB"))
        self.noise_knob.follow()

    def _show_ctle_knobs(self, is_on):
        menu = self.controls.ctle_menu
        is_available = self.controls.channel_menu.rate in REFERENCE_CTLE_RATES
        has_adc = menu.is_reference or (is_available and self.setting("boost") == 0.0)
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
