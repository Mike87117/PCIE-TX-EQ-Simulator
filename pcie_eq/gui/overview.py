"""
The window with the overview: on both tabs a screen that shows the eye after every stage at once.

It uses the controls, the settings and the analysis windows of the window that "python main.py --old" starts, and
arranges them in another way. NrzPage and Pam4Page have the two screens.
"""

from dataclasses import replace

from PyQt5.QtCore import QElapsedTimer, Qt
from PyQt5.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from pcie_eq.gui.constants import REALTIME_EYE_INTERVAL_MS, REALTIME_EYE_TRACES
from pcie_eq.gui.help_language import english_tip
from pcie_eq.gui.nrz_page import NrzPage
from pcie_eq.gui.pam4_page import Pam4Page
from pcie_eq.gui.window import PCIeTxEqSimulator
from pcie_eq.lessons import WINDOW_EXAMPLES
from pcie_eq.link_result import last_stage
from pcie_eq.overview_texts import OVERVIEW_DETAILS, OVERVIEW_PLOTS, OVERVIEW_SETUP
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle

__all__ = ["OverviewSimulator"]


def _with_reference_ctle(config, channel_menu, ctle_menu):
    """The CTLE of these screens is the reference CTLE, also while it is off."""
    if ctle_menu.is_reference or config.ctle_gain > 0.0 or channel_menu.rate not in REFERENCE_CTLE_RATES:
        return config
    return replace(config, reference_ctle=ReferenceCtle(channel_menu.rate, ctle_menu.adc_db))


class OverviewSimulator(PCIeTxEqSimulator):
    """The usual window with the overview on both tabs."""

    def __init__(self):
        super().__init__()
        self.phase_hint.tune = self.nrz_page.best_phase
        for page in self.pages:
            page.lesson_strip.go(0)
        self.undo_history.forget_steps()

    starts_with_mv = sweeps_loss_first = True

    def window_setup(self, name):
        return OVERVIEW_SETUP.get(name) or super().window_setup(name)

    def window_details(self, name):
        details = super().window_details(name)
        if name not in OVERVIEW_DETAILS:
            return details
        lines = details.split("\n")
        for index, text in OVERVIEW_DETAILS[name].items():
            lines[index] = text
        return "\n".join(lines)

    def plot_help(self, name, text):
        return OVERVIEW_PLOTS.get(name, text)

    def window_example(self, name, is_pam4):
        setup = WINDOW_EXAMPLES.get(name, (None, None))[is_pam4]
        return None if setup is None else lambda: self.pages[is_pam4].use_example(setup)

    def init_ui(self):
        super().init_ui()
        self._pam4_timer = QElapsedTimer()
        self._pam4_timer.start()
        # The usual arrangement stays alive out of sight, because its controls belong to the settings.
        self._usual_pages = []
        for tab in (self.nrz_tab, self.pam4_tab):
            usual_page = QWidget(self)
            usual_page.setLayout(tab.layout())
            usual_page.hide()
            self._usual_pages.append(usual_page)

    def _build_pages(self):
        self.nrz_page, self.pam4_page = self.pages = NrzPage(self), Pam4Page(self)
        for tab, page in zip((self.nrz_tab, self.pam4_tab), self.pages):
            layout = QVBoxLayout(tab)
            layout.setContentsMargins(9, 7, 9, 9)
            layout.addWidget(page)

    def fill_tool_buttons(self):
        """The usual buttons, and a row next to the tabs with what concerns the whole link."""
        super().fill_tool_buttons()
        self._build_pages()
        self.toolbars = QStackedWidget()
        for page in self.pages:
            self.toolbars.addWidget(page.build_toolbar())
        self.tabs.setCornerWidget(self.toolbars, Qt.TopRightCorner)
        self.tabs.currentChanged.connect(self.toolbars.setCurrentIndex)

    def is_out_of_sight(self, widget):
        return any(page.isAncestorOf(widget) for page in self._usual_pages)

    def screen_help(self):
        return [
            ("NRZ Screen", self.nrz_page.help_entries()), ("PAM4 Screen", self.pam4_page.help_entries()),
            ("PAM4: Reset", [(action.text(), english_tip(action)) for action in self.pam4_page.reset_actions.values()]),
        ]

    # ---------- Settings ----------

    def nrz_search_config(self):
        return _with_reference_ctle(self.nrz_config(), self.channel_menu, self.ctle_menu)

    def pam4_search_config(self):
        return _with_reference_ctle(self.pam4_config(), self.pam4_channel_menu, self.pam4_ctle_menu)

    def nrz_rx_stage(self):
        """The analysis windows measure what the receiver gets."""
        return last_stage(self.nrz_config())

    def pam4_rx_stage(self):
        # pam4_config() itself needs the stage.
        if any(self.pam4_dfe_taps_current):
            return "DFE"
        return "CTLE" if self.pam4_ctle_menu.is_reference or self.pam4_ctle_boost_current > 0.0 else "Channel"

    def lesson_states(self):
        return tuple(page.lesson_state() for page in self.pages)

    def restore_lessons(self, states):
        for page, state in zip(self.pages, states):
            page.restore_lesson(state)

    def load_settings(self, path):
        lessons = self.lesson_states()
        for page in self.pages:
            page.lesson_strip.is_paused = True  # The file must not fulfill the task.
        try:
            super().load_settings(path)
        except (OSError, ValueError):
            self.restore_lessons(lessons)
            raise
        for page in self.pages:
            page.show_lesson(False)
            page.forget_last_change()
        # A file does not say what Auto has chosen. The phase goes on following if it is the automatic one.
        # The taps come first, because the best phase depends on whether they are automatic.
        for hint in (self.dfe_hint, self.phase_hint, self.pam4_dfe_hint):
            if any(hint.current()) and hint.tune() == hint.current():
                hint.remember()
        self.full_refresh()
        self.pam4_full_refresh()
        self.undo_history.mark_saved()

    def on_reset_channel(self):
        self.nrz_page.reset_channel()

    def on_reset_rx(self):
        self.nrz_page.reset_receiver()

    def on_reset_all(self):
        self.nrz_page.reset_all()

    # ---------- Drawing ----------

    def redraw_all(self):
        self.nrz_page.redraw()

    def update_nrz_realtime(self):
        if self.should_update_realtime_eye():
            self.nrz_page.redraw(REALTIME_EYE_TRACES)

    def pam4_redraw_all(self):
        if not self.pam4_page.is_slider_down():
            self.pam4_page.redraw()
        elif self._pam4_timer.hasExpired(REALTIME_EYE_INTERVAL_MS):
            self.pam4_page.redraw(REALTIME_EYE_TRACES)
            self._pam4_timer.restart()

    def on_pam4_slider_released(self):
        self.pam4_full_refresh()
