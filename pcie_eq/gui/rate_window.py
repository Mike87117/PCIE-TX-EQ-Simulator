"""Window that shows the best equalization of one lossy line at several data rates."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from math import sqrt

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton, QTableWidget,
    QVBoxLayout,
)

from pcie_eq.crosstalk import NEAR_END
from pcie_eq.eq_search import search_equalization, search_key
from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.channel_menu import NRZ_RATES, PAM4_RATES
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.ctle_menu import DEFAULT_ADC_DB
from pcie_eq.gui.preset_table import BEST_COLOR, make_item, opening_texts
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, TARGETS, UPDATE_DELAY_MS, format_rate
from pcie_eq.gui.value_edit import format_rms
from pcie_eq.impairments import MAX_JITTER_RMS_UI
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle
from pcie_eq.statistical_eye import DEFAULT_TARGET

__all__ = ["RateWindow"]

# A search needs seconds. It must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="data-rates")
# The largest noise that a tab can have.
MAX_NOISE_RMS = 0.2
CLOSED_COLOR = QColor(250, 218, 218)
HEADERS = [
    "Data Rate", "Line Loss (dB)", "Noise (RMS)", "Jitter (RMS)", "Best Preset", "CTLE", "Height", "Width (UI)", "Eye",
]
NOTE = (
    "Each data rate uses the same line, so a higher rate has more loss. It gets the best TX preset and the best Adc "
    "of its PCIe reference CTLE, with Auto sampling phase and Auto DFE taps, and is measured after the DFE. "
    "Other data rates have no reference CTLE here.\n"
    "Click a row to use its line and all of its settings in the tab of its modulation. A bold row is in use there.\n"
    "Noise, jitter, crosstalk and the number of DFE taps come from the tab of the same modulation. They do not change "
    "with the data rate, except the noise with Keep Noise Density and the jitter with Keep Jitter in Time.\n"
    "Calculated for endless random data. This is a teaching model and not a compliance result."
)


@dataclass(frozen=True)
class _Case:
    """One data rate with the present settings."""
    rate: str
    loss_db: float
    config: NrzSimulationConfig | Pam4SimulationConfig
    symbol_rate: float
    target: float
    key: tuple

    @property
    def is_too_much_jitter(self):
        """The simulation cannot have this jitter. The eye is closed at its limit already, even without a line."""
        return self.config.jitter_rms > MAX_JITTER_RMS_UI

    @property
    def is_pam4(self):
        return isinstance(self.config, Pam4SimulationConfig)


def _picoseconds(jitter_rms, symbol_rate):
    return f"{jitter_rms / symbol_rate * 1e12:.3f} ps"


def _noise_density(noise_rms, symbol_rate):
    """The noise is spread evenly up to half of the sample rate. The full transmitter level counts as 1 V."""
    return f"{noise_rms / sqrt(symbol_rate * SPB / 2) * 1e9:.1f} nV/sqrt(Hz)"


def _describe_tab(name, config, menu):
    crosstalk = "no crosstalk"
    if config.crosstalk is not None:
        kind = "near-end" if config.crosstalk.kind == NEAR_END else "far-end"
        crosstalk = f"{kind} crosstalk {config.crosstalk.strength:.3f}"
    return (
        f"{name} tab at {menu.rate}: noise {format_rms(config.noise_rms)} ({_noise_density(config.noise_rms, menu.symbol_rate)}), "
        f"jitter {format_rms(config.jitter_rms)} UI ({_picoseconds(config.jitter_rms, menu.symbol_rate)}), {crosstalk}, "
        f"{len(config.dfe_taps)} DFE taps"
    )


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

        self.summary = QLabel()
        self.start_button = QPushButton("Calculate")
        self.start_button.setAutoDefault(False)
        self.start_button.clicked.connect(self.start)
        top = QHBoxLayout()
        top.addWidget(self.summary, 1)
        top.addWidget(self.start_button, 0, Qt.AlignTop)
        self.noise_box = QCheckBox("Keep Noise Density")
        self.noise_box.setToolTip(
            "On: the noise of each tab keeps its density, so a receiver with a higher data rate and a larger\n"
            "bandwidth gets more of it: 1.41 times the noise at twice the rate.\n"
            "The setting of a tab belongs to the data rate that is selected there.\n"
            "Off: the noise is the same at every rate."
        )
        self.noise_box.toggled.connect(self.start)
        self.jitter_box = QCheckBox("Keep Jitter in Time")
        self.jitter_box.setToolTip(
            "On: the jitter of each tab keeps its time in ps, so it is a larger part of a UI at a higher rate.\n"
            "The setting of a tab belongs to the data rate that is selected there.\n"
            "Off: the jitter is the same part of a UI at every rate."
        )
        self.jitter_box.toggled.connect(self.start)
        options = QHBoxLayout()
        options.addWidget(self.noise_box)
        options.addWidget(self.jitter_box)
        options.addStretch()
        self.progress = QProgressBar()
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(policy)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        # Its texts are longer than those of the other columns.
        self.table.horizontalHeader().setSectionResizeMode(HEADERS.index("Jitter (RMS)"), QHeaderView.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.cellClicked.connect(self._on_row_chosen)
        self.table.cellActivated.connect(self._on_row_chosen)
        self.settings_label = QLabel()
        note = QLabel(NOTE)
        note.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(options)
        layout.addWidget(self.progress)
        layout.addWidget(self.table)
        layout.addWidget(self.settings_label)
        layout.addWidget(note)
        resize_within_screen(self, 980, 470, main_window.screen())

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
        self._waiting = [case for case in self._cases if self._is_missing(case)]
        self._started = 0
        self._start_next()
        self._draw()

    def _make_cases(self):
        line = self._channel_menus()[self._is_pam4]
        if line.line_loss_db is None:
            return []
        cases = []
        for (name, config, menu), rates in zip(self._tabs(), (NRZ_RATES, PAM4_RATES)):
            for rate, symbol_rate in rates.items():
                if rate not in REFERENCE_CTLE_RATES:
                    continue
                loss_db, channel = line.line_at(symbol_rate)
                ratio = symbol_rate / menu.symbol_rate
                at_rate = replace(
                    config, channel=channel, reference_ctle=ReferenceCtle(rate, DEFAULT_ADC_DB),
                    noise_rms=config.noise_rms * (sqrt(ratio) if self.noise_box.isChecked() else 1.0),
                    jitter_rms=config.jitter_rms * (ratio if self.jitter_box.isChecked() else 1.0),
                )
                target = DEFAULT_TARGET[name]
                # A value that was converted to another rate and back can differ in its last digit.
                rounded = replace(at_rate, noise_rms=round(at_rate.noise_rms, 9), jitter_rms=round(at_rate.jitter_rms, 9))
                cases.append(_Case(rate, loss_db, at_rate, symbol_rate, target, search_key(rounded, target)))
        return cases

    def _tabs(self):
        """Return the name, the config and the ChannelMenu of both tabs."""
        return zip(("NRZ", "PAM4"), (self._nrz_config(), self._pam4_config()), self._channel_menus())

    def _result(self, case):
        """Return the best setting, or None if there is none for the present settings."""
        results = (stored for (rate, *_), stored in self._found.items() if rate == case.rate)
        return next((found for key, found in results if key == case.key), None)

    def _is_missing(self, case):
        return not case.is_too_much_jitter and self._result(case) is None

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
        return self._result(case) is not None and case.config.noise_rms <= MAX_NOISE_RMS

    # ---------- Drawing ----------

    def _draw(self):
        self.table.setRowCount(len(self._cases))
        for row, case in enumerate(self._cases):
            found = self._result(case)
            noise, jitter = case.config.noise_rms, case.config.jitter_rms
            texts, tip, color = [case.rate, f"{case.loss_db:.1f}"], "", None
            is_in_use = found is not None and self._is_in_use[case.is_pam4](found.result)
            texts.append(f"{noise:.4f}" if noise > 0.0 else "none")
            texts.append(f"{jitter:.4f} UI = {_picoseconds(jitter, case.symbol_rate)}" if jitter > 0.0 else "none")
            if case.is_too_much_jitter:
                texts += ["-", "-", "closed", "closed", f"Closed at {_target_name(case.target)}"]
                tip = f"More than {MAX_JITTER_RMS_UI:g} UI of jitter closes the eye with every setting, so none was tried."
                color = CLOSED_COLOR
            elif found is not None:
                is_open = found.opening.height > 0.0
                preset, config = found.result.preset, found.result.config
                texts += [
                    preset if case.is_pam4 else f"Preset {preset}",
                    f"Adc {config.reference_ctle.adc_db} dB", *opening_texts(found.opening),
                    f"{'Open' if is_open else 'Closed'} at {_target_name(case.target)}",
                ]
                tip = f"Error rate at the sampling phase: {format_rate(found.opening.error_rate)}"
                tab = "PAM4" if case.is_pam4 else "NRZ"
                if is_in_use:
                    tip += f"\nIn use in the {tab} tab."
                elif self._can_apply(case):
                    tip += f"\nClick to use it in the {tab} tab."
                else:
                    tip += f"\nThe {tab} tab can have a noise of at most {MAX_NOISE_RMS:g}, so this row cannot be used there."
                color = BEST_COLOR if is_open else CLOSED_COLOR
            for column in range(len(HEADERS)):
                item = make_item(texts[column] if column < len(texts) else "", is_best=False)
                if column == len(HEADERS) - 1 and color is not None:
                    item.setBackground(color)
                item.setToolTip(tip)
                font = item.font()
                font.setBold(is_in_use)
                item.setFont(font)
                self.table.setItem(row, column, item)
        self.progress.setVisible(self.is_busy())
        self.start_button.setEnabled(bool(self._cases) and not self.is_busy())
        self.summary.setText("\n".join(self._describe()))
        tabs = self._tabs() if self._cases else ()
        self.settings_label.setText("\n".join(_describe_tab(*tab) for tab in tabs))

    def _describe(self):
        if not self._cases:
            return [f"The channel of the {self._tab_name} tab is not a lossy line.",
                    "Select Lossy Line or Lossy Line + Reflection as its Channel Model."]
        lines = [f"Line of the {self._tab_name} tab: {self._channel_menus()[self._is_pam4].describe_line()}"]
        if self.is_busy():
            count = self._started + len(self._waiting)
            return [*lines, f"Searching at {self._searched.rate} ({self._started} of {count})..."]
        if any(self._is_missing(case) for case in self._cases):
            return [*lines, "The settings have changed. Press Calculate."]
        opened = [
            case.rate for case in self._cases
            if not case.is_too_much_jitter and self._result(case).opening.height > 0.0
        ]
        closed = [case.rate for case in self._cases if case.rate not in opened]
        parts = [f"{word} at {', '.join(rates)}" for word, rates in (("open", opened), ("closed", closed)) if rates]
        return [*lines, f"The eye is {', and '.join(parts)}."]


def _find_best(config, target, report):
    return search_equalization(config, target, report)[0]


def _target_name(target):
    return next(name for name, value in TARGETS.items() if value == target)
