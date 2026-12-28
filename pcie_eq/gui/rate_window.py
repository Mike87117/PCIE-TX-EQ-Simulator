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
from pcie_eq.gui.help_language import explanation_label, set_explanation, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.preset_table import BEST_COLOR, make_item
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, TARGETS, UPDATE_DELAY_MS, format_rate
from pcie_eq.gui.value_edit import format_rms
from pcie_eq.impairments import MAX_DCD_UI, MAX_DJ_UI, MAX_JITTER_RMS_UI
from pcie_eq.models import NrzSimulationConfig, Pam4SimulationConfig
from pcie_eq.reference_ctle import REFERENCE_CTLE_RATES, ReferenceCtle
from pcie_eq.statistical_eye import DEFAULT_TARGET

__all__ = ["RateWindow"]

# A search needs seconds. It must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="data-rates")
# The largest noise that a tab can have.
MAX_NOISE_RMS = 0.2
CLOSED_COLOR, BELOW_LIMITS_COLOR = QColor(250, 218, 218), QColor(255, 236, 179)
HEADERS = [
    "Data Rate", "Line Loss (dB)", "Noise (RMS)", "Jitter (RMS)", "Best Preset", "CTLE", "Height", "Width (UI)", "Eye",
]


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
    def is_beyond_model(self):
        """The simulation cannot have this DJ or DCD. The eye may still be open, so the result is not known."""
        return self.config.jitter_dj > MAX_DJ_UI or self.config.jitter_dcd > MAX_DCD_UI

    @property
    def can_be_searched(self):
        return not self.is_too_much_jitter and not self.is_beyond_model

    @property
    def is_pam4(self):
        return isinstance(self.config, Pam4SimulationConfig)


def _picoseconds(jitter_rms, symbol_rate):
    return f"{jitter_rms / symbol_rate * 1e12:.3f} ps"


def _bounded_jitter(config, symbol_rate):
    """Return a text for the DJ and one for the DCD, without those that are off."""
    return [
        f"{name} {format_rms(value)} UI ({_picoseconds(value, symbol_rate)})"
        for name, value in (("DJ", config.jitter_dj), ("DCD", config.jitter_dcd)) if value > 0.0
    ]


def _noise_density(noise_rms, symbol_rate, level_mv):
    """The noise is spread evenly up to half of the sample rate."""
    return f"{noise_rms * level_mv / sqrt(symbol_rate * SPB / 2) * 1e6:.1f} nV/sqrt(Hz)"


def _describe_tab(name, config, menu, level_mv):
    crosstalk = "no crosstalk"
    if config.crosstalk is not None:
        kind = "near-end" if config.crosstalk.kind == NEAR_END else "far-end"
        crosstalk = f"{kind} crosstalk {config.crosstalk.strength:.3f}"
    density = _noise_density(config.noise_rms, menu.symbol_rate, level_mv)
    bounded = "".join(f"{text}, " for text in _bounded_jitter(config, menu.symbol_rate))
    return (
        f"{name} tab at {menu.rate}: noise {format_rms(config.noise_rms)} ({density}), "
        f"jitter {format_rms(config.jitter_rms)} UI ({_picoseconds(config.jitter_rms, menu.symbol_rate)}), {bounded}{crosstalk}, "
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

        self.summary = explanation_label("")
        self.start_button = QPushButton("Calculate")
        self.start_button.setAutoDefault(False)
        set_tip(self.start_button, "Calculate the rows that do not fit the present settings any more.")
        self.start_button.clicked.connect(self.start)
        top = QHBoxLayout()
        top.addWidget(self.summary, 1)
        top.addWidget(self.start_button, 0, Qt.AlignTop)
        self.noise_box = QCheckBox("Keep Noise Density")
        set_tip(
            self.noise_box,
            "On: the noise of each tab keeps its density, so a receiver with a higher data rate and a larger\n"
            "bandwidth gets more of it: 1.41 times the noise at twice the rate.\n"
            "The setting of a tab belongs to the data rate that is selected there.\n"
            "Off: the noise is the same at every rate."
        )
        self.noise_box.toggled.connect(self.start)
        self.jitter_box = QCheckBox("Keep Jitter in Time")
        set_tip(
            self.jitter_box,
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

        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["Compare Data Rates"]))
        layout.addLayout(top)
        layout.addLayout(options)
        layout.addWidget(self.progress)
        layout.addWidget(self.table)
        layout.addWidget(self.settings_label)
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
                jitter_ratio = ratio if self.jitter_box.isChecked() else 1.0
                at_rate = replace(
                    config, channel=channel, reference_ctle=ReferenceCtle(rate, DEFAULT_ADC_DB),
                    noise_rms=config.noise_rms * (sqrt(ratio) if self.noise_box.isChecked() else 1.0),
                    jitter_rms=config.jitter_rms * jitter_ratio,
                    jitter_dj=config.jitter_dj * jitter_ratio, jitter_dcd=config.jitter_dcd * jitter_ratio,
                )
                target = DEFAULT_TARGET[name]
                # A value that was converted to another rate and back can differ in its last digit.
                rounded = replace(at_rate, **{
                    name: round(getattr(at_rate, name), 9) for name in ("noise_rms", "jitter_rms", "jitter_dj", "jitter_dcd")
                })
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
            self._draw()
            set_explanation(self.summary, f"{self._searched.rate}: {type(error).__name__}: {error}")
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

    def on_units_changed(self):
        """Show the results in another unit, or with other limits."""
        self._draw()

    def _draw(self):
        units = self.parent().units
        first = units.for_tab(self._is_pam4)
        self.table.setHorizontalHeaderLabels([
            {"Height": f"Height{first.voltage_unit}", "Width (UI)": f"Width{first.time_unit}"}.get(name, name) for name in HEADERS
        ])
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
            elif case.is_beyond_model:
                texts += ["-", "-", "-", "-", "Not calculated"]
                tip = f"The simulation can have a DJ and a DCD of at most {MAX_DJ_UI:g} UI each, so this rate was not tried."
            elif found is not None:
                is_open, at_rate = found.opening.height > 0.0, units.at(case.rate)
                preset, config = found.result.preset, found.result.config
                texts += [
                    preset if case.is_pam4 else f"Preset {preset}",
                    f"Adc {config.reference_ctle.adc_db} dB", *at_rate.opening_cells(found.opening),
                    f"Closed at {_target_name(case.target)}" if not is_open
                    else f"Open at {_target_name(case.target)}" if not at_rate.has_limits
                    else f"{'Passes' if at_rate.passes(found.opening) else 'Below limits'} at {_target_name(case.target)}",
                ]
                tip = "\n".join(filter(None, (
                    f"Error rate at the sampling phase: {format_rate(found.opening.error_rate)}",
                    at_rate.verdict(found.opening, case.target),
                )))
                tab = "PAM4" if case.is_pam4 else "NRZ"
                if is_in_use:
                    tip += f"\nIn use in the {tab} tab."
                elif self._can_apply(case):
                    tip += f"\nClick to use it in the {tab} tab."
                else:
                    tip += f"\nThe {tab} tab can have a noise of at most {MAX_NOISE_RMS:g}, so this row cannot be used there."
                color = (
                    CLOSED_COLOR if not is_open
                    else BELOW_LIMITS_COLOR if at_rate.is_below_limits(found.opening, case.target) else BEST_COLOR
                )
            limit = self._channel_menus()[self._is_pam4].explain_reflection_limit(case.symbol_rate)
            tip = "\n".join(filter(None, (tip, ", ".join(_bounded_jitter(case.config, case.symbol_rate)), limit)))
            for column in range(len(HEADERS)):
                item = make_item(texts[column] if column < len(texts) else "", is_best=False)
                if column == len(HEADERS) - 1 and color is not None:
                    item.setBackground(color)
                set_tip(item, tip)
                font = item.font()
                font.setBold(is_in_use)
                item.setFont(font)
                self.table.setItem(row, column, item)
        self.progress.setVisible(self.is_busy())
        self.start_button.setEnabled(bool(self._cases) and not self.is_busy())
        set_explanation(self.summary, "\n".join(self._describe()))
        tabs = self._tabs() if self._cases else ()
        self.settings_label.setText("\n".join(_describe_tab(*tab, first.level_mv) for tab in tabs))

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
            if case.can_be_searched and self._result(case).opening.height > 0.0
        ]
        unknown = [case.rate for case in self._cases if case.is_beyond_model and not case.is_too_much_jitter]
        closed = [case.rate for case in self._cases if case.rate not in (*opened, *unknown)]
        parts = [
            f"{word} at {', '.join(rates)}"
            for word, rates in (("open", opened), ("closed", closed), ("not calculated", unknown)) if rates
        ]
        lines.append(f"The eye is {', and '.join(parts)}.")
        units = self.parent().units
        below = [
            case.rate for case in self._cases
            if case.rate in opened and units.at(case.rate).is_below_limits(self._result(case).opening, case.target)
        ]
        return [*lines, f"It is below the limits at {', '.join(below)}."] if below else lines


def _find_best(config, target, report):
    return search_equalization(config, target, report)[0]


def _target_name(target):
    return next(name for name, value in TARGETS.items() if value == target)
