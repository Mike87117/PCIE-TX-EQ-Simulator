"""Window that shows the best equalization of one lossy line at several data rates."""

from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QProgressBar, QPushButton, QTableWidget,
    QVBoxLayout,
)

from pcie_eq.eq_search import search_equalization
from pcie_eq.gui import theme
from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.answer_head import AnswerHead, details_label
from pcie_eq.gui.help_language import explanation_label, set_explanation, set_tip
from pcie_eq.gui.preset_table import BEST_COLOR, make_item
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, UPDATE_DELAY_MS
from pcie_eq.rate_view import (
    BELOW_LIMITS, CLOSED, KEEP_JITTER_TIP, KEEP_NOISE_TIP, NO_LINE, OPEN, RATE_COLUMNS, can_apply, describe_rates,
    describe_tab, make_cases, rate_headers, rate_row,
)
from pcie_eq.window_answers import NO_ANSWER, PLAIN, Answer, Phrase, rate_answer, waiting_answer

__all__ = ["RateWindow"]

# A search needs seconds. It must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="data-rates")
CLOSED_COLOR, BELOW_LIMITS_COLOR = QColor(250, 218, 218), QColor(255, 236, 179)
_COLORS = {CLOSED: CLOSED_COLOR, BELOW_LIMITS: BELOW_LIMITS_COLOR, OPEN: BEST_COLOR}


class RateWindow(QDialog):
    """
    Non-modal window for the line of one tab. The missing rows are calculated when it opens, and with the button.

    channel_menus() returns the ChannelMenu of the NRZ and of the PAM4 tab. The line comes from the tab of this
    window. nrz_config() and pam4_config() return the simulation configs of the tabs, for everything except the
    channel and the CTLE. apply and is_in_use hold one function for each tab: apply(result, rate, menu) uses a
    result with the line of a ChannelMenu, and is_in_use(result) tells whether the tab has these settings.
    """

    def __init__(self, main_window, is_pam4, channel_menus, nrz_config, pam4_config, *, apply, is_in_use):
        super().__init__(main_window)
        tab_name = "PAM4" if is_pam4 else "NRZ"
        self.setWindowTitle(f"Compare Data Rates of the {tab_name} Line")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._tab_name, self._is_pam4, self._channel_menus = tab_name, is_pam4, channel_menus
        self._nrz_config, self._pam4_config = nrz_config, pam4_config
        self._apply, self._is_in_use = apply, is_in_use
        self._cases = []
        # The key of the settings and the result, for each data rate with each choice of the two options.
        self._found = {}
        self._waiting, self._started = [], 0
        self._search = self._searched = None
        self._error = None  # The key of the settings, and the text.

        self.head = AnswerHead(main_window, "Compare Data Rates")
        self.summary = explanation_label("")
        self.summary.setStyleSheet(f"color: {theme.MUTED};")
        self.start_button = QPushButton("Calculate")
        self.start_button.setAutoDefault(False)
        set_tip(self.start_button, "Calculate the rows that do not fit the present settings any more.")
        self.start_button.clicked.connect(self.start)
        self.noise_box = QCheckBox("Keep Noise Density")
        set_tip(self.noise_box, KEEP_NOISE_TIP)
        self.noise_box.toggled.connect(self.start)
        self.jitter_box = QCheckBox("Keep Jitter in Time")
        set_tip(self.jitter_box, KEEP_JITTER_TIP)
        self.jitter_box.toggled.connect(self.start)
        options = QHBoxLayout()
        options.addWidget(self.noise_box)
        options.addWidget(self.jitter_box)
        options.addStretch()
        options.addWidget(self.start_button)
        self.progress = QProgressBar()
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(policy)
        self.table = QTableWidget(0, RATE_COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        # The texts of the jitter are longer than those of the other columns.
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.cellClicked.connect(self._on_row_chosen)
        self.table.cellActivated.connect(self._on_row_chosen)
        self.settings_label = details_label()

        layout = QVBoxLayout(self)
        layout.addWidget(self.head)
        layout.addLayout(options)
        layout.addWidget(self.progress)
        layout.addWidget(self.table)
        layout.addWidget(self.summary)
        layout.addWidget(self.settings_label)
        resize_within_screen(self, 980, 580, main_window.screen())

        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_search)
        # Preparing the lines is too slow for every step of a slider.
        self._follow = QTimer(self)
        self._follow.setSingleShot(True)
        self._follow.setInterval(UPDATE_DELAY_MS)
        self._follow.timeout.connect(self._take_settings)

    def hideEvent(self, event):
        if not event.spontaneous():  # Not when the window is only minimized.
            self._follow.stop()
            self._stop()
        super().hideEvent(event)

    def show_window(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self._take_settings()
        if not self.is_busy():
            self.start()

    def is_busy(self):
        return self._search is not None

    def follow_settings(self):
        """Call after every change of a setting."""
        if self.isVisible():
            self._follow.start()

    def start(self):
        """Calculate every row that has no result for the present settings."""
        self._stop()
        self._follow.stop()
        self._error = None
        self._cases = self._make_cases()
        self._waiting = [case for case in self._cases if self._is_missing(case)]
        self._started = 0
        self._start_next()
        self._draw()

    def _make_cases(self):
        return make_cases(
            self._channel_menus()[self._is_pam4], self._tabs(), self.noise_box.isChecked(), self.jitter_box.isChecked()
        )

    def _tabs(self):
        """Return the name, the config and the data rate of both tabs."""
        rates = (menu.rate for menu in self._channel_menus())
        return list(zip(("NRZ", "PAM4"), (self._nrz_config(), self._pam4_config()), rates))

    def _result(self, case):
        """Return the best setting, or None if there is none for the present settings."""
        results = (stored for (rate, *_), stored in self._found.items() if rate == case.rate)
        return next((found for key, found in results if key == case.key), None)

    def _is_missing(self, case):
        return case.can_be_searched and self._result(case) is None

    def _take_settings(self):
        """Show the results that still belong to the settings, and stop a search that does not."""
        cases = self._make_cases()
        if self.is_busy() and [case.key for case in cases] != [case.key for case in self._cases]:
            self._stop()
        self._cases = cases
        self._draw()

    def _start_next(self):
        if self._waiting:
            self._searched = self._waiting.pop(0)
            self._started += 1
            self._search = BackgroundJob(_WORKER, _find_best, self._searched.config, self._searched.target)
            self._poll.start()

    def _stop(self):
        self._poll.stop()
        self._waiting = []
        if self._search is not None:
            self._search.is_stopped = True
            self._search = None

    def _check_search(self):
        search = self._search
        if not search.future.done():
            count = self._started + len(self._waiting)
            self.progress.setRange(0, 100 * count)
            self.progress.setValue(round(100 * (self._started - 1 + search.done / search.total)))
            return
        self._poll.stop()
        self._search = None
        error = search.future.exception()
        if error:
            self._waiting = []
            self._error = self._searched.key, f"{self._searched.rate}: {type(error).__name__}: {error}"
            self._draw()
            return
        slot = self._searched.rate, self.noise_box.isChecked(), self.jitter_box.isChecked()
        self._found[slot] = self._searched.key, search.future.result()
        self._start_next()
        self._draw()

    def _on_row_chosen(self, row, _column):
        # Text that is still being typed, and a change that was just made, count too.
        self.parent().finish_editing()
        self._take_settings()
        case = self._cases[row] if row < len(self._cases) else None
        if case is None or not self._can_apply(case):
            return
        self._apply[case.is_pam4](self._result(case).result, case.rate, self._channel_menus()[self._is_pam4])
        self._take_settings()

    def _can_apply(self, case):
        return self._result(case) is not None and can_apply(case)

    # ---------- Drawing ----------

    def on_units_changed(self):
        """Show the results in another unit, or with other limits."""
        self._draw()

    def _draw(self):
        units = self.parent().units
        first = units.for_tab(self._is_pam4)
        self.table.setHorizontalHeaderLabels(rate_headers(first))
        line = self._channel_menus()[self._is_pam4]
        self.table.setRowCount(len(self._cases))
        for row, case in enumerate(self._cases):
            found = self._result(case)
            is_in_use = found is not None and self._is_in_use[case.is_pam4](found.result)
            texts, tip, state = rate_row(case, found, units.at(case.rate), is_in_use, line)
            for column, text in enumerate(texts):
                item = make_item(text, is_best=False)
                if column == len(texts) - 1 and state is not None:
                    item.setBackground(_COLORS[state])
                set_tip(item, tip)
                font = item.font()
                font.setBold(is_in_use)
                item.setFont(font)
                self.table.setItem(row, column, item)
        self.progress.setVisible(self.is_busy())
        self.start_button.setEnabled(bool(self._cases) and not self.is_busy())
        set_explanation(self.summary, "\n".join(self._describe()))
        self.head.show_answer(self._answer())
        tabs = self._tabs() if self._cases else ()
        self.settings_label.setText("\n".join(describe_tab(*tab, first.level_mv) for tab in tabs))

    def _has_failed(self):
        return self._error is not None and any(case.key == self._error[0] for case in self._cases)

    def _answer(self):
        if not self._cases:
            return Answer(PLAIN, Phrase("The loss of this channel is not known at other data rates"))
        if self.is_busy():
            return waiting_answer(self._started, self._started + len(self._waiting))
        if self._has_failed():
            return NO_ANSWER
        if any(self._is_missing(case) for case in self._cases):
            return Answer(PLAIN, Phrase("The settings have changed. Press Calculate."))
        return rate_answer(self._cases, {case.rate: self._result(case) for case in self._cases}, self.parent().units.at)

    def _describe(self):
        if not self._cases:
            return [NO_LINE.format(self._tab_name)]
        lines = [f"Line of the {self._tab_name} tab: {self._channel_menus()[self._is_pam4].describe_line()}"]
        if self.is_busy():
            count = self._started + len(self._waiting)
            return [*lines, f"Searching at {self._searched.rate} ({self._started} of {count})..."]
        if self._has_failed():
            return [self._error[1]]
        if any(self._is_missing(case) for case in self._cases):
            return [*lines, "The settings have changed. Press Calculate."]
        results = {case.rate: self._result(case) for case in self._cases}
        return [*lines, *describe_rates(self._cases, results, self.parent().units.at)]


def _find_best(config, target, report):
    return search_equalization(config, target, report)[0]
