"""Window that shows the best equalization of one lossy line at several data rates."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton, QTableWidget, QVBoxLayout,
)

from pcie_eq.crosstalk import NEAR_END
from pcie_eq.eq_search import search_equalization, search_key
from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.channel_menu import NRZ_RATES, PAM4_RATES
from pcie_eq.gui.ctle_menu import DEFAULT_ADC_DB
from pcie_eq.gui.preset_table import BEST_COLOR, make_item, opening_texts
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, TARGETS, UPDATE_DELAY_MS, format_rate
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle
from pcie_eq.statistical_eye import DEFAULT_TARGET

__all__ = ["RateWindow"]

# A search needs seconds. It must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="data-rates")
CLOSED_COLOR = QColor(250, 218, 218)
HEADERS = ["Data Rate", "Line Loss (dB)", "Best Preset", "CTLE", "Height", "Width (UI)", "Eye"]
NOTE = (
    "Each data rate uses the same line, so a higher rate has more loss. It gets the best TX preset and the best Adc "
    "of its PCIe reference CTLE, with Auto sampling phase and Auto DFE taps, and is measured after the DFE. "
    "Other data rates have no reference CTLE here.\n"
    "Noise, jitter, crosstalk and the number of DFE taps come from the tab of the same modulation. They do not change "
    "with the data rate.\n"
    "Calculated for endless random data. This is a teaching model and not a compliance result."
)


@dataclass(frozen=True)
class _Case:
    """One data rate with the present settings."""
    rate: str
    loss_db: float
    config: NrzSimulationConfig | Pam4SimulationConfig
    target: float
    key: tuple


def _describe_config(config):
    crosstalk = "no crosstalk"
    if config.crosstalk is not None:
        kind = "near-end" if config.crosstalk.kind == NEAR_END else "far-end"
        crosstalk = f"{kind} crosstalk {config.crosstalk.strength:.3f}"
    return (
        f"noise {config.noise_rms:.3f}, jitter {config.jitter_rms:.3f} UI, {crosstalk}, "
        f"{len(config.dfe_taps)} DFE taps"
    )


class RateWindow(QDialog):
    """
    Non-modal window for the line of one tab. The missing rows are calculated when it opens, and with the button.

    channel_menu() returns the ChannelMenu with the line. nrz_config() and pam4_config() return the simulation
    configs of the tabs, for everything except the channel and the CTLE.
    """

    def __init__(self, main_window, tab_name, channel_menu, nrz_config, pam4_config):
        super().__init__(main_window)
        self.setWindowTitle(f"Compare Data Rates of the {tab_name} Line")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._tab_name, self._channel_menu = tab_name, channel_menu
        self._nrz_config, self._pam4_config = nrz_config, pam4_config
        self._cases = []
        self._found = {}  # For each data rate the key of the settings, and the result.
        self._waiting, self._started = [], 0
        self._search = self._searched = None

        self.summary = QLabel()
        self.start_button = QPushButton("Calculate")
        self.start_button.setAutoDefault(False)
        self.start_button.clicked.connect(self.start)
        top = QHBoxLayout()
        top.addWidget(self.summary, 1)
        top.addWidget(self.start_button, 0, Qt.AlignTop)
        self.progress = QProgressBar()
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(policy)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.settings_label = QLabel()
        note = QLabel(NOTE)
        note.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.progress)
        layout.addWidget(self.table)
        layout.addWidget(self.settings_label)
        layout.addWidget(note)
        resize_within_screen(self, 860, 440, main_window.screen())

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
        self._cases = self._make_cases()
        self._waiting = [case for case in self._cases if self._result(case) is None]
        self._started = 0
        self._start_next()
        self._draw()

    def _make_cases(self):
        menu = self._channel_menu()
        if menu.line_loss_db is None:
            return []
        cases = []
        for name, rates, config in (("NRZ", NRZ_RATES, self._nrz_config()), ("PAM4", PAM4_RATES, self._pam4_config())):
            for rate, symbol_rate in rates.items():
                if rate not in REFERENCE_CTLE_RATES:
                    continue
                loss_db, channel = menu.line_at(symbol_rate)
                at_rate = replace(config, channel=channel, reference_ctle=ReferenceCtle(rate, DEFAULT_ADC_DB))
                target = DEFAULT_TARGET[name]
                cases.append(_Case(rate, loss_db, at_rate, target, search_key(at_rate, target)))
        return cases

    def _result(self, case):
        """Return the best setting, or None if there is none for the present settings."""
        key, found = self._found.get(case.rate, (None, None))
        return found if key == case.key else None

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
            self._draw()
            self.summary.setText(f"{self._searched.rate}: {type(error).__name__}: {error}")
            return
        self._found[self._searched.rate] = self._searched.key, search.future.result()
        self._start_next()
        self._draw()

    # ---------- Drawing ----------

    def _draw(self):
        self.table.setRowCount(len(self._cases))
        for row, case in enumerate(self._cases):
            found = self._result(case)
            texts, tip, color = [case.rate, f"{case.loss_db:.1f}"], "", None
            if found is not None:
                is_open = found.opening.height > 0.0
                preset, config = found.result.preset, found.result.config
                texts += [
                    preset if isinstance(config, Pam4SimulationConfig) else f"Preset {preset}",
                    f"Adc {config.reference_ctle.adc_db} dB", *opening_texts(found.opening),
                    f"{'Open' if is_open else 'Closed'} at {_target_name(case.target)}",
                ]
                tip = f"Error rate at the sampling phase: {format_rate(found.opening.error_rate)}"
                color = BEST_COLOR if is_open else CLOSED_COLOR
            for column in range(len(HEADERS)):
                item = make_item(texts[column] if column < len(texts) else "", is_best=False)
                if column == len(HEADERS) - 1 and color is not None:
                    item.setBackground(color)
                item.setToolTip(tip)
                self.table.setItem(row, column, item)
        self.progress.setVisible(self.is_busy())
        self.start_button.setEnabled(bool(self._cases) and not self.is_busy())
        self.summary.setText("\n".join(self._describe()))
        by_type = {type(case.config): case.config for case in self._cases}
        self.settings_label.setText("\n".join(
            f"{name} tab: {_describe_config(by_type[kind])}"
            for name, kind in (("NRZ", NrzSimulationConfig), ("PAM4", Pam4SimulationConfig)) if kind in by_type
        ))

    def _describe(self):
        if not self._cases:
            return [f"The channel of the {self._tab_name} tab is not a lossy line.",
                    "Select Lossy Line or Lossy Line + Reflection as its Channel Model."]
        lines = [f"Line of the {self._tab_name} tab: {self._channel_menu().describe_line()}"]
        results = {case.rate: self._result(case) for case in self._cases}
        if self.is_busy():
            count = self._started + len(self._waiting)
            return [*lines, f"Searching at {self._searched.rate} ({self._started} of {count})..."]
        if None in results.values():
            return [*lines, "The settings have changed. Press Calculate."]
        opened = [rate for rate, found in results.items() if found.opening.height > 0.0]
        closed = [rate for rate in results if rate not in opened]
        parts = [f"{word} at {', '.join(rates)}" for word, rates in (("open", opened), ("closed", closed)) if rates]
        return [*lines, f"The eye is {', and '.join(parts)}."]


def _find_best(config, target, report):
    return search_equalization(config, target, report)[0]


def _target_name(target):
    return next(name for name, value in TARGETS.items() if value == target)
