"""Window that compares all TX presets and applies the one that is clicked."""

from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.gui.constants import SPB
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, TARGETS, format_rate, make_target_combo
from pcie_eq.preset_compare import SmallestOpening, best_opening, best_preset, preset_statistical_eye, smallest_opening

__all__ = ["PresetTable", "format_numbers", "make_item", "opening_texts", "preset_headers", "preset_texts"]

# Long enough that dragging a slider does not recalculate every preset at each step.
UPDATE_DELAY_MS = 200
BEST_COLOR = QColor(214, 240, 214)
# All statistical eyes together can need seconds. The calculation must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preset-table")
_FAILED = SmallestOpening(height=0.0, width_ui=0.0, error_rate=1.0)

NRZ_NOTE = (
    "Every preset uses its own Auto sampling phase. In the DFE view it also uses its own Auto DFE taps.\n"
    "Click a row to apply the preset with these receiver settings. The selected row is the preset in use."
)
PAM4_NOTE = (
    "In the DFE view, every preset uses its own Auto DFE taps, and a click applies them too.\n"
    "Click a row to apply the preset. The selected row is the preset in use."
)
LIMIT_NOTE = (
    "Height and Width are calculated for endless random data, and the largest height is the best. "
    "The simulated eye and the errors come from one short sequence.\n"
    "This is a simplified model: small differences are not meaningful, "
    "and these are not recommended settings for real hardware."
)


def format_numbers(values, digits):
    # Adding 0.0 turns -0.0 into 0.0.
    return " / ".join(f"{round(float(value), digits) + 0.0:.{digits}f}" for value in values)


def opening_texts(opening):
    """Return the height and the width."""
    if opening.height <= 0.0:
        return "closed", "closed"
    return format_numbers([opening.height], 4), format_numbers([opening.width_ui], 3)


def preset_headers(stage, is_pam4):
    return [
        "Preset", "TX Taps (C-2 / C-1 / C+1)" if is_pam4 else "Pre / De (dB)", "Height", "Width (UI)",
        "Simulated Eye", "Errors", "Phase (UI)", *(["DFE Taps"] if stage == "DFE" else []),
    ]


def preset_texts(result, height_and_width, is_pam4):
    """Return one row of a table with these headers."""
    return [
        result.preset if is_pam4 else f"Preset {result.preset}", format_numbers(result.tx, 3 if is_pam4 else 2),
        *height_and_width, format_numbers([result.eye], 4), f"{result.errors} of {result.measured}",
        format_numbers([result.phase / SPB], 3),
        *([format_numbers(result.dfe_taps, 3)] if result.dfe_taps is not None else []),
    ]


def make_item(text, is_best):
    item = QTableWidgetItem(text)
    item.setTextAlignment(Qt.AlignCenter)
    if is_best:
        item.setBackground(BEST_COLOR)
        font = item.font()
        font.setBold(True)
        item.setFont(font)
    return item


class PresetTable(QDialog):
    """
    Non-modal comparison window. It follows its tab's settings while it is open.

    compare() returns (stage name, results), apply(result) uses a preset, and current()
    returns the name of the active preset.
    """

    def __init__(self, main_window, title, is_pam4, compare, apply, current):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._is_pam4 = is_pam4
        self._compare, self._apply, self._current = compare, apply, current
        self.results = []
        # The statistical eye of each result, an exception if it failed, or None while it is missing.
        self._eyes = []
        self._job = self._job_result = None

        self.summary = QLabel()
        self.target_combo = make_target_combo(is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        top = QHBoxLayout()
        top.addWidget(self.summary, 1)
        top.addWidget(QLabel("Target error rate:"), 0, Qt.AlignTop)
        top.addWidget(self.target_combo, 0, Qt.AlignTop)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.cellClicked.connect(self._on_row_chosen)
        self.table.cellActivated.connect(self._on_row_chosen)
        note = QLabel(f"{PAM4_NOTE if is_pam4 else NRZ_NOTE}\n{LIMIT_NOTE}")
        note.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table)
        layout.addWidget(note)
        resize_within_screen(self, 960, 580, main_window.screen())

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_DELAY_MS)
        self._timer.timeout.connect(self.update_now)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_job)
        # An open window would otherwise outlive the main window and keep the program running.
        main_window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.parent() and event.type() == QEvent.Close:
            self.close()
        return super().eventFilter(watched, event)

    def show_table(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.update_now()

    def is_busy(self):
        return self._job is not None or self._timer.isActive()

    def schedule_update(self):
        """Recalculate soon if the window is open. Repeated calls wait for the last one."""
        if self.isVisible():
            self._timer.start()

    def update_now(self):
        self._timer.stop()
        old = list(zip(self.results, self._eyes))
        self.results = self._compare()[1]
        # Applying a preset changes nothing here, so finished eyes are kept.
        self._eyes = [
            next((eye for before, eye in old if eye is not None and before.config == result.config
                  and before.stage == result.stage), None)
            for result in self.results
        ]
        self._start_job()
        self._draw()
        self._select_current()

    def _start_job(self):
        """Calculate the first missing statistical eye. One at a time, so that changes take effect soon."""
        if self._job is not None or not self.isVisible():
            return
        missing = next((result for result, eye in zip(self.results, self._eyes) if eye is None), None)
        if missing is not None:
            self._job, self._job_result = _WORKER.submit(preset_statistical_eye, missing), missing
            self._poll.start()

    def _check_job(self):
        if not self._job.done():
            return
        self._poll.stop()
        job, done, self._job, self._job_result = self._job, self._job_result, None, None
        for row, result in enumerate(self.results):
            # The settings can have changed since the start.
            if result.config == done.config and result.stage == done.stage:
                self._eyes[row] = job.exception() or job.result()
        self._start_job()
        self._draw()

    def _openings(self):
        """Return the statistical opening of each preset, or None where it is not calculated yet."""
        target = TARGETS[self.target_combo.currentText()]
        return [
            None if eye is None else _FAILED if isinstance(eye, Exception) else smallest_opening(eye, target)
            for eye in self._eyes
        ]

    def _draw(self):
        if not self.results:
            return
        openings = self._openings()
        best = None if None in openings else best_opening(openings)
        headers = preset_headers(self.results[0].stage, self._is_pam4)
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        smallest = "\nThe smallest of the three eyes counts." if self._is_pam4 else ""
        self.table.horizontalHeaderItem(2).setToolTip(
            f"Statistical eye height at the target error rate.{smallest}"
        )
        self.table.horizontalHeaderItem(3).setToolTip(
            f"Statistical eye width around the sampling phase, at the target error rate.{smallest}"
        )
        self.table.horizontalHeaderItem(4).setToolTip(
            f"Measured against the sent symbols. A value of 0 or less means that the eye is closed.{smallest}"
        )
        self.table.setRowCount(len(self.results))
        for row, (result, opening) in enumerate(zip(self.results, openings)):
            texts = preset_texts(result, self._opening_texts(row, opening), self._is_pam4)
            if row == best:
                texts[0] += " (best)"
            for column, text in enumerate(texts):
                item = make_item(text, is_best=row == best)
                if column in (2, 3) and opening is not None:
                    item.setToolTip(self._rate_text(row, opening))
                self.table.setItem(row, column, item)
        header = self.table.horizontalHeader()
        for column in range(len(headers)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeToContents if column in (1, 7) else QHeaderView.Stretch
            )
        self._write_summary(openings, best)

    def _opening_texts(self, row, opening):
        if opening is None:
            return "...", "..."
        if isinstance(self._eyes[row], Exception):
            return "failed", "failed"
        return opening_texts(opening)

    def _rate_text(self, row, opening):
        eye = self._eyes[row]
        if isinstance(eye, Exception):
            return f"{type(eye).__name__}: {eye}"
        return f"Error rate at the sampling phase: {format_rate(opening.error_rate)}"

    def _write_summary(self, openings, best):
        lines = [f"Measured after: {self.results[0].stage}"]
        if None in openings:
            done = len(openings) - openings.count(None)
            lines.append(f"Calculating height and width... {done} of {len(openings)} presets done")
        elif best is not None:
            found = openings[best]
            lines.append(
                f"Best at {self.target_combo.currentText()}: {self._name(self.results[best])}, "
                f"height {found.height:.4f}, width {found.width_ui:.3f} UI"
            )
        else:
            row = min(range(len(openings)), key=lambda index: openings[index].error_rate)
            lines.append(
                f"No preset reaches {self.target_combo.currentText()}. Lowest error rate: "
                f"{self._name(self.results[row])}, {format_rate(openings[row].error_rate)}"
            )
        simulated = best_preset(self.results)
        lines.append(
            f"In the {self.results[0].measured} simulated symbols: "
            + ("every eye is closed" if simulated is None
               else f"largest eye {self._name(simulated)}, {simulated.eye:.4f}")
        )
        self.summary.setText("\n".join(lines))

    def _name(self, result):
        return result.preset if self._is_pam4 else f"Preset {result.preset}"

    def _select_current(self):
        rows = [row for row, result in enumerate(self.results) if self._name(result) == self._current()]
        if rows:
            self.table.selectRow(rows[0])
        else:
            self.table.clearSelection()

    def _on_row_chosen(self, row, _column):
        self._apply(self.results[row])
        self._select_current()
