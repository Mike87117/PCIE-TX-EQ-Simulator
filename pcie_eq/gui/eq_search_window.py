"""Window that searches for the best TX preset and CTLE setting, and applies the one that is clicked."""

from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton, QTableWidget, QVBoxLayout,
)

from pcie_eq.eq_search import search_equalization, search_key
from pcie_eq.gui.background_job import BackgroundJob
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import explanation_label, link_label, set_tip
from pcie_eq.gui.help_texts import WINDOW_SETUP
from pcie_eq.gui.preset_table import dfe_taps_text, format_numbers, make_item, mark_limits
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, TARGETS, format_rate, make_target_combo

__all__ = ["EqSearchWindow"]

# A search needs seconds. It must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="eq-search")


class EqSearchWindow(QDialog):
    """
    Non-modal window. A search starts when the window opens, and again with the button or a new target.

    config() returns the simulation config, apply(result) uses a setting, and is_current(result) tells
    whether it is in use.
    """

    def __init__(self, main_window, title, is_pam4, config, apply, is_current):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._is_pam4 = is_pam4
        self._config, self._apply, self._is_current = config, apply, is_current
        self.found = []
        self._key = self._search = self._units = None

        self.summary = QLabel()
        self.target_combo = make_target_combo(is_pam4)
        self.target_combo.currentIndexChanged.connect(self.start_search)
        self.search_button = QPushButton("Search Again")
        self.search_button.setAutoDefault(False)
        set_tip(self.search_button, "Search again with the present settings.")
        self.search_button.clicked.connect(self.start_search)
        top = QHBoxLayout()
        top.addWidget(self.summary, 1)
        top.addWidget(link_label(QLabel("Target error rate:"), self.target_combo), 0, Qt.AlignTop)
        top.addWidget(self.target_combo, 0, Qt.AlignTop)
        top.addWidget(self.search_button, 0, Qt.AlignTop)
        self.progress = QProgressBar()
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.cellClicked.connect(self._on_row_chosen)
        self.table.cellActivated.connect(self._on_row_chosen)

        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(WINDOW_SETUP["Find Best Equalization"]))
        layout.addLayout(top)
        layout.addWidget(self.progress)
        layout.addWidget(self.table)
        resize_within_screen(self, 1000, 580, main_window.screen())

        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_search)

    def hideEvent(self, event):
        if not event.spontaneous():  # Not when the window is only minimized.
            self._stop()
        super().hideEvent(event)

    def show_window(self):
        self.show()
        self.raise_()
        self.activateWindow()
        if not self.is_busy() and not (self.found and self._is_up_to_date()):
            self.start_search()
        elif self._units != self._units_now():
            self._draw()

    def is_busy(self):
        return self._search is not None

    def start_search(self):
        self._stop()
        self.found = []
        config = self._config()
        self._key = search_key(config, self._target())
        self._search = BackgroundJob(_WORKER, search_equalization, config, self._target())
        self._poll.start()
        self._draw()

    def follow_settings(self):
        """Call after every change of a setting. Results for other settings must not be applied."""
        if not self.isVisible():
            return
        if self.is_busy() and not self._is_up_to_date():
            self._stop()
        if self._units != self._units_now():
            self._draw()  # The data rate can change the unit and the limits, but not the results.
        elif not self.is_busy():
            self._write_status()
            self._select_current()

    def on_units_changed(self):
        """Show the results in another unit, or with other limits."""
        self._draw()

    def _units_now(self):
        return self.parent().units.for_tab(self._is_pam4)

    def _target(self):
        return TARGETS[self.target_combo.currentText()]

    def _is_up_to_date(self):
        return self._key == search_key(self._config(), self._target())

    def _stop(self):
        self._poll.stop()
        if self._search is not None:
            self._search.is_stopped = True
            self._search = None

    def _check_search(self):
        search = self._search
        self.progress.setRange(0, search.total)
        self.progress.setValue(search.done)
        if not search.future.done():
            return
        self._stop()
        error = search.future.exception()
        self.found = [] if error else search.future.result()
        self._draw()
        if error:
            self.summary.setText(f"{type(error).__name__}: {error}")

    def _draw(self):
        self._units = units = self._units_now()
        headers = [
            "Preset", "TX Taps (C-2 / C-1 / C+1)" if self._is_pam4 else "Pre / De (dB)", "CTLE",
            f"Height{units.voltage_unit}", f"Width{units.time_unit}", f"Simulated Eye{units.voltage_unit}", "Errors", "Phase (UI)",
            "DFE Taps",
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.found))
        for row, setting in enumerate(self.found):
            result, opening = setting.result, setting.opening
            is_open = opening.height > 0.0
            texts = [
                self._preset(result), format_numbers(result.tx, 3 if self._is_pam4 else 2), self._ctle(result),
                *units.opening_cells(opening),
                units.voltage_cell(result.eye), f"{result.errors} of {result.measured}", format_numbers([result.phase / SPB], 3),
                dfe_taps_text(result.dfe_taps),
            ]
            for column, text in enumerate(texts):
                item = make_item(text, is_best=row == 0 and is_open)
                if column in (3, 4):
                    set_tip(item, "\n".join(filter(None, (
                        f"Error rate at the sampling phase: {format_rate(opening.error_rate)}",
                        mark_limits(item, opening, self._target(), units),
                    ))))
                elif column == 8:
                    item.setToolTip(format_numbers(result.dfe_taps, 3))
                self.table.setItem(row, column, item)
        header = self.table.horizontalHeader()
        for column in range(len(headers)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeToContents if column in (1, 5, 8) else QHeaderView.Stretch
            )
        self._write_status()
        self._select_current()

    def _write_status(self):
        """Update everything around the table, and allow a click only while the results are valid."""
        self.progress.setVisible(self.is_busy())
        lines = ["Measured after: DFE"]
        is_valid = bool(self.found) and self._is_up_to_date()
        if self.is_busy():
            lines.append("Searching...")
        elif not is_valid:
            lines.append("The settings have changed. Press Search Again.")
        else:
            result, opening = self.found[0].result, self.found[0].opening
            name = f"{self._preset(result)} with {self._ctle(result)}"
            target = self.target_combo.currentText()
            if opening.height > 0.0:
                lines.append(
                    f"Best at {target}: {name}, height {self._units.voltage(opening.height)}, "
                    f"width {self._units.time(opening.width_ui)}"
                )
            else:
                lines.append(f"Nothing reaches {target}. Lowest error rate: {name}, {format_rate(opening.error_rate)}")
        self.table.setEnabled(is_valid)
        self.summary.setText("\n".join(lines))

    def _preset(self, result):
        return result.preset if self._is_pam4 else f"Preset {result.preset}"

    def _ctle(self, result):
        reference = result.config.reference_ctle
        return f"Boost {result.config.ctle_gain:.1f}" if reference is None else f"Adc {reference.adc_db} dB"

    def _select_current(self):
        rows = [row for row, setting in enumerate(self.found) if self._is_current(setting.result)]
        if rows:
            self.table.selectRow(rows[0])
        else:
            self.table.clearSelection()

    def _on_row_chosen(self, row, _column):
        self._apply(self.found[row].result)
        self._select_current()
