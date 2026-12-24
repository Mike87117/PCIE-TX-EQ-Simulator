"""Window that compares all TX presets and applies the one that is clicked."""

from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QAbstractItemView, QDialog, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout

from pcie_eq.gui.constants import SPB
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.preset_compare import best_preset

__all__ = ["PresetTable"]

# Long enough that dragging a slider does not recalculate every preset at each step.
UPDATE_DELAY_MS = 200
BEST_COLOR = QColor(214, 240, 214)

NRZ_NOTE = (
    "Every preset uses its own Auto sampling phase. In the DFE view it also uses its own Auto DFE taps.\n"
    "Click a row to apply the preset with these receiver settings. The selected row is the preset in use."
)
PAM4_NOTE = (
    "In the DFE view, every preset uses its own Auto DFE taps, and a click applies them too.\n"
    "Click a row to apply the preset. The selected row is the preset in use."
)
LIMIT_NOTE = (
    "One short sequence in a simplified model: small differences are not meaningful, "
    "and these are not recommended settings for real hardware."
)


def _numbers(values, digits):
    # Adding 0.0 turns -0.0 into 0.0.
    return " / ".join(f"{round(float(value), digits) + 0.0:.{digits}f}" for value in values)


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

        self.summary = QLabel()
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
        layout.addWidget(self.summary)
        layout.addWidget(self.table)
        layout.addWidget(note)
        resize_within_screen(self, 760, 520, main_window.screen())

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(UPDATE_DELAY_MS)
        self._timer.timeout.connect(self.update_now)
        # An open window would otherwise outlive the main window and keep the program running.
        main_window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.parent() and event.type() == QEvent.Close:
            self.close()
        return super().eventFilter(watched, event)

    def show_table(self):
        self.update_now()
        self.show()
        self.raise_()
        self.activateWindow()

    def schedule_update(self):
        """Recalculate soon if the window is open. Repeated calls wait for the last one."""
        if self.isVisible():
            self._timer.start()

    def update_now(self):
        self._timer.stop()
        stage, self.results = self._compare()
        best = best_preset(self.results)
        measured = self.results[0].measured
        headers = ["Preset", "TX Taps (C-2 / C-1 / C+1)" if self._is_pam4 else "Pre / De (dB)",
                   "Min Eye" if self._is_pam4 else "Eye", f"Errors (of {measured})", "Phase (UI)"]
        if stage == "DFE":
            headers.append("DFE Taps")
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeaderItem(2).setToolTip(
            "Measured against the sent symbols. A value of 0 or less means that the eye is closed."
        )
        self.table.setRowCount(len(self.results))
        for row, result in enumerate(self.results):
            texts = [self._name(result), _numbers(result.tx, 3 if self._is_pam4 else 2), _numbers([result.eye], 4),
                     str(result.errors), _numbers([result.phase / SPB], 3)]
            if stage == "DFE":
                texts.append(_numbers(result.dfe_taps, 3))
            if result is best:
                texts[0] += " (best)"
            for column, text in enumerate(texts):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                if result is best:
                    item.setBackground(BEST_COLOR)
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row, column, item)
        header = self.table.horizontalHeader()
        for column in range(len(headers)):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeToContents if column in (1, 5) else QHeaderView.Stretch
            )
        self._select_current()

        where = f"Measured after: {stage}    "
        found = "Every eye is closed." if best is None else f"Largest eye: {self._name(best)}, {best.eye:.4f}"
        self.summary.setText(where + found)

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
