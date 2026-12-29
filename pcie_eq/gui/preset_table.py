"""Window that compares all TX presets and applies the one that is clicked."""

from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.gui.answer_head import BAR_ROLE, AnswerHead, BarDelegate, details_label
from pcie_eq.gui.help_language import link_label, set_tip
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.statistical_window import POLL_MS, make_target_combo
from pcie_eq.preset_compare import SmallestOpening, best_opening, preset_statistical_eye, smallest_opening
from pcie_eq.preset_view import (
    describe_presets, opening_tip, preset_header_tips, preset_headers, preset_name, preset_texts,
)
from pcie_eq.result_texts import TARGETS, format_numbers
from pcie_eq.window_answers import NO_ANSWER, preset_answer

__all__ = ["PresetTable", "draw_bars", "make_columns_box", "make_item", "mark_limits", "show_columns"]

# Long enough that dragging a slider does not recalculate every preset at each step.
UPDATE_DELAY_MS = 200
BEST_COLOR = QColor(214, 240, 214)
# The simulated eye, the errors, the sampling phase and the DFE taps.
_EXPERT_COLUMNS = range(4, 8)
BELOW_LIMITS_COLOR = QColor(198, 40, 40)
# All statistical eyes together can need seconds. The calculation must not touch any Qt object.
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preset-table")
_FAILED = SmallestOpening(height=0.0, width_ui=0.0, error_rate=1.0)


def mark_limits(item, opening, target, units):
    """Show a height or a width in red if the eye is below the limits, and explain it."""
    if units.is_below_limits(opening, target):
        item.setForeground(BELOW_LIMITS_COLOR)
    set_tip(item, opening_tip(opening, target, units))


def make_item(text, is_best):
    item = QTableWidgetItem(text)
    item.setTextAlignment(Qt.AlignCenter)
    if is_best:
        item.setBackground(BEST_COLOR)
        font = item.font()
        font.setBold(True)
        item.setFont(font)
    return item


def draw_bars(table, column, heights):
    """Show the height of each row also as a bar. A height is None while it is not calculated."""
    largest = max((height for height in heights if height), default=0.0)
    for row, height in enumerate(heights):
        table.item(row, column).setData(BAR_ROLE, height / largest if height else 0.0)


def make_columns_box(table, columns):
    """Return the box that shows the columns that only an expert needs."""
    box = QCheckBox("All Columns")
    set_tip(box, "Also show the simulated eye, the errors, the sampling phase and the DFE taps.")

    box.toggled.connect(lambda is_checked: show_columns(table, columns, is_checked))
    show_columns(table, columns, False)
    return box


def show_columns(table, columns, is_shown):
    """Call this also after a change of the number of columns, because new ones are visible."""
    for column in columns:
        table.setColumnHidden(column, not is_shown)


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

        self.head = AnswerHead(main_window, "Compare Presets")
        self.summary = details_label()
        self.target_combo = make_target_combo(is_pam4)
        self.target_combo.currentIndexChanged.connect(self._draw)
        top = QHBoxLayout()
        top.addWidget(link_label(QLabel("Target Error Rate"), self.target_combo))
        top.addWidget(self.target_combo)
        top.addStretch()
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.cellClicked.connect(self._on_row_chosen)
        self.table.cellActivated.connect(self._on_row_chosen)
        self._bars = BarDelegate(self)
        self.table.setItemDelegateForColumn(2, self._bars)
        self.table.setColumnCount(8)
        self.columns_box = make_columns_box(self.table, _EXPERT_COLUMNS)

        layout = QVBoxLayout(self)
        layout.addWidget(self.head)
        layout.addLayout(top)
        layout.addWidget(self.table)
        layout.addWidget(self.columns_box)
        layout.addWidget(self.summary)
        resize_within_screen(self, 960, 720, main_window.screen())

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_DELAY_MS)
        self._timer.timeout.connect(self.update_now)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._check_job)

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
            self.head.set_waiting(True)

    def on_units_changed(self):
        """Show the results in another unit, or with other limits."""
        self._draw()
        self._select_current()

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
        self.head.set_waiting(False)
        self._draw()
        self._select_current()

    def hideEvent(self, event):
        if not event.spontaneous():  # Not when the window is only minimized.
            self._timer.stop()  # A change that still waits is calculated when the window opens again.
        super().hideEvent(event)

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
        openings, units = self._openings(), self.parent().units.for_tab(self._is_pam4)
        target = TARGETS[self.target_combo.currentText()]
        best = None if None in openings else best_opening(openings)
        headers = preset_headers(self.results[0].stage, self._is_pam4, units)
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        show_columns(self.table, _EXPERT_COLUMNS, self.columns_box.isChecked())
        for column, tip in preset_header_tips(self._is_pam4).items():
            set_tip(self.table.horizontalHeaderItem(column), tip)
        self.table.setRowCount(len(self.results))
        for row, (result, opening) in enumerate(zip(self.results, openings)):
            texts = preset_texts(result, self._opening_texts(row, opening, units), units)
            if row == best:
                texts[0] += " (best)"
            for column, text in enumerate(texts):
                item = make_item(text, is_best=row == best)
                if column in (2, 3) and opening is not None:
                    if isinstance(self._eyes[row], Exception):
                        set_tip(item, f"{type(self._eyes[row]).__name__}: {self._eyes[row]}")
                    else:
                        mark_limits(item, opening, target, units)
                elif column == 7:
                    item.setToolTip(format_numbers(result.dfe_taps, 3))
                self.table.setItem(row, column, item)
        draw_bars(self.table, 2, [opening and opening.height for opening in openings])
        header = self.table.horizontalHeader()
        for column in range(len(headers)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeToContents if column in (1, 4, 7) else QHeaderView.Stretch
            )
        self.summary.setText("\n".join(
            describe_presets(self.results, openings, best, self.target_combo.currentText(), units)
        ))

        self._answer()

    def _answer(self):
        if self._eyes and all(isinstance(eye, Exception) for eye in self._eyes):
            self.head.show_answer(NO_ANSWER)
            return
        openings, target = self._openings(), TARGETS[self.target_combo.currentText()]
        best = None if None in openings else best_opening(openings)
        units = self.parent().units.for_tab(self._is_pam4)
        self.head.show_answer(preset_answer(self.results, openings, best, self._current(), target, units))

    def _opening_texts(self, row, opening, units):
        if opening is None:
            return "...", "..."
        if isinstance(self._eyes[row], Exception):
            return "failed", "failed"
        return units.opening_cells(opening)

    def _select_current(self):
        rows = [row for row, result in enumerate(self.results) if preset_name(result) == self._current()]
        if rows:
            self.table.selectRow(rows[0])
        else:
            self.table.clearSelection()
        if self.results:
            self._answer()

    def _on_row_chosen(self, row, _column):
        self._apply(self.results[row])
        self._select_current()
