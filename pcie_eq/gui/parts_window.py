"""Window that edits the parts of the channel model Cascaded Parts, and shows the loss of each."""

import os
from dataclasses import replace

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from pcie_eq.cascade import (
    CAPACITANCE_LIMITS_FF, DELAY_LIMITS_PS, EXAMPLES, FREQUENCY_LIMITS_GHZ, LOSS_LIMITS_DB, MAX_PARTS, OHM_LIMITS, Part,
    calculate_cascade, part_loss, use_file,
)
from pcie_eq.gui.channel_menu import CASCADE
from pcie_eq.gui.help_language import explanation_label, link_label, set_explanation, set_tip
from pcie_eq.gui.help_texts import PARTS_SETUP
from pcie_eq.gui.screen_fit import resize_within_screen
from pcie_eq.gui.value_edit import ValueEdit
from pcie_eq.touchstone import load_touchstone

__all__ = ["MAX_NAME", "PartsWindow"]

MAX_NAME = 40
CHOOSE_EXAMPLE = "Load Example"
# Heading, field of Part, limits and explanation of the columns with numbers.
_COLUMNS = (
    ("Loss (dB)", "loss_db", LOSS_LIMITS_DB,
     "Loss of the part alone, at the frequency in Loss Given at. Half comes from the conductor, and half from the dielectric."),
    ("Impedance (Ω)", "impedance_ohm", OHM_LIMITS, "Differential impedance of the part. A change between parts reflects the signal."),
    ("Delay (ps)", "delay_ps", DELAY_LIMITS_PS, "Time the signal needs through the part, one way. It decides when echoes arrive."),
    ("C In (fF)", "c_in_ff", CAPACITANCE_LIMITS_FF,
     "Capacitance from each line to ground at the input of the part, such as a die pad or a via."),
    ("C Out (fF)", "c_out_ff", CAPACITANCE_LIMITS_FF,
     "Capacitance from each line to ground at the output of the part, such as a die pad or a via."),
)
_NAME, _RESULT = 0, len(_COLUMNS) + 1
_FILE_FIELDS = ("loss_db", "impedance_ohm", "delay_ps")


class PartsWindow(QDialog):
    """Non-modal window that follows the channel of its tab while it is open. channel_menu() returns the ChannelMenu."""

    def __init__(self, main_window, title, channel_menu):
        super().__init__(main_window)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._channel_menu = channel_menu
        self._shown = None

    def _build(self):
        self.example_combo = QComboBox()
        self.example_combo.addItems([CHOOSE_EXAMPLE, *EXAMPLES])
        set_tip(
            self.example_combo,
            "Replace all parts with an example. It has the largest loss that a link of this PCIe generation may have.\n"
            "The name of the example is shown until you change a part. Edit > Undo brings your parts back."
        )
        self.example_combo.activated.connect(self._on_example)
        self.frequency_edit = self._number_box(
            FREQUENCY_LIMITS_GHZ, "Frequency that the losses in the table belong to. The loss at other frequencies follows from it."
        )
        self.termination_edit = self._number_box(
            OHM_LIMITS, "Differential resistance of the transmitter and of the receiver. Another impedance next to them reflects."
        )
        top = QHBoxLayout()
        top.addWidget(self.example_combo)
        top.addStretch()
        for name, edit in (("Loss Given at (GHz)", self.frequency_edit), ("Termination (Ω)", self.termination_edit)):
            top.addWidget(link_label(QLabel(name), edit))
            top.addWidget(edit)

        self.table = QTableWidget(0, _RESULT + 1)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(_NAME, QHeaderView.Stretch)
        tips = ["Any name, from the transmitter at the top to the receiver at the bottom.", *(column[3] for column in _COLUMNS)]
        for index, (heading, tip) in enumerate(zip(["Part", *(column[0] for column in _COLUMNS)], tips)):
            self.table.setHorizontalHeaderItem(index, QTableWidgetItem(heading))
            set_tip(self.table.horizontalHeaderItem(index), tip)
        self.table.setHorizontalHeaderItem(_RESULT, QTableWidgetItem())
        set_tip(
            self.table.horizontalHeaderItem(_RESULT),
            "Loss of the part alone at the Nyquist frequency of the selected data rate."
        )
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.currentCellChanged.connect(lambda *_: self._update_buttons())

        buttons = QHBoxLayout()
        self.add_button = self._button("Add Part", "Add a line behind the selected part.", self._on_add)
        self.file_button = self._button(
            "Load S-params...",
            "Use a .s2p or .s4p file for the selected part, instead of its loss, impedance and delay.", self._on_file
        )
        self.line_button = self._button("Remove File", "Use loss, impedance and delay for the selected part again.", self._on_line)
        self.up_button = self._button("Move Up", "Move the selected part towards the transmitter.", lambda: self._on_move(-1))
        self.down_button = self._button("Move Down", "Move the selected part towards the receiver.", lambda: self._on_move(1))
        self.delete_button = self._button("Delete Part", "Delete the selected part.", self._on_delete)
        for button in (
            self.add_button, self.file_button, self.line_button, self.up_button, self.down_button, self.delete_button,
        ):
            buttons.addWidget(button)

        self.message = explanation_label("")
        self.summary = QLabel()
        layout = QVBoxLayout(self)
        layout.addWidget(explanation_label(PARTS_SETUP))
        layout.addLayout(top)
        layout.addWidget(self.table, stretch=1)
        layout.addLayout(buttons)
        layout.addWidget(self.message)
        layout.addWidget(self.summary)
        resize_within_screen(self, 800, 420, self.parent().screen())

    def _number_box(self, limits, tip):
        edit = ValueEdit()
        edit.set_range(*limits, 1)
        set_tip(edit, f"{tip}\n{edit.range_text}")
        edit.setFixedWidth(60)
        edit.committed.connect(self._on_values)
        return edit

    def _button(self, text, tip, clicked):
        button = QPushButton(text)
        button.setAutoDefault(False)  # Enter ends the editing of a cell, and must not press a button.
        set_tip(button, tip)
        button.clicked.connect(clicked)
        return button

    def show_window(self):
        if self.layout() is None:
            self._build()
        self.show()
        self.raise_()
        self.activateWindow()
        self.follow_settings()

    def follow_settings(self):
        """Show the parts again if the window is open and they, the data rate or the model have changed."""
        if not self.isVisible():
            return
        menu = self._channel_menu()
        shown = menu.cascade, menu.rate, menu.model == CASCADE
        if self._shown is None or self._shown[0] is not shown[0] or self._shown[1:] != shown[1:]:
            self._shown = shown
            self._fill()

    # ---------- Showing ----------

    def _fill(self, message=""):
        menu = self._channel_menu()
        cascade, nyquist = menu.cascade, menu.symbol_rate / 2
        whole = calculate_cascade(cascade)
        # A file that is too short for the data rate can only be here while another channel model is in use.
        losses = [part_loss(cascade, part, nyquist) for part in cascade.parts]
        row = max(0, self.table.currentRow())
        self.table.blockSignals(True)
        self.table.horizontalHeaderItem(_RESULT).setText(f"At {nyquist / 1e9:g} GHz (dB)")
        self.table.setRowCount(len(cascade.parts))
        for index, (part, loss) in enumerate(zip(cascade.parts, losses)):
            self._set_cell(index, _NAME, part.name, True)
            for column, (_, field, _, _) in enumerate(_COLUMNS, 1):
                in_file = part.data is not None and field in _FILE_FIELDS
                self._set_cell(index, column, "file" if in_file else f"{getattr(part, field):g}", not in_file)
            self._set_cell(index, _RESULT, f"{loss:.1f}", False)
            if part.data is not None:
                self.table.item(index, _NAME).setToolTip(part.file_name)
        self.table.setCurrentCell(min(row, len(cascade.parts) - 1), max(0, self.table.currentColumn()))
        self.table.blockSignals(False)
        # Changed parts are no example any more. The first entry then tells what the box is for.
        example = next((name for name, parts in EXAMPLES.items() if parts == cascade), CHOOSE_EXAMPLE)
        self.example_combo.setCurrentText(example)
        self.frequency_edit.show_value(f"{cascade.loss_frequency_ghz:g}")
        self.termination_edit.show_value(f"{cascade.termination_ohm:g}")
        self._update_buttons()

        if not message and menu.model != CASCADE:
            message = "The channel model is not Cascaded Parts now, so these parts are not used."
        self._show_message(message)
        # Rounded first, so that the shown numbers add up.
        total, alone = round(whole.loss_db(nyquist), 1), round(sum(losses), 1)
        largest = max(range(len(losses)), key=losses.__getitem__)
        self.summary.setText(
            f"Whole channel at Nyquist ({nyquist / 1e9:g} GHz): {total:.1f} dB = {alone:.1f} dB of the parts "
            f"{'-' if total < alone else '+'} {abs(total - alone):.1f} dB from reflections and capacitances\n"
            f"Largest loss: {cascade.parts[largest].name}, {losses[largest]:.1f} dB"
            + (f" ({losses[largest] / alone:.0%} of the parts)" if alone > 0 else "")
        )

    def _set_cell(self, row, column, text, is_editable):
        item = QTableWidgetItem(text)
        flags = Qt.ItemIsSelectable | Qt.ItemIsEnabled
        item.setFlags(flags | Qt.ItemIsEditable if is_editable else flags)
        if column != _NAME:
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if not is_editable:
            item.setForeground(Qt.darkGray)
        self.table.setItem(row, column, item)

    def _show_message(self, text):
        set_explanation(self.message, text)
        self.message.setVisible(bool(text))

    def _update_buttons(self):
        parts, row = self._channel_menu().cascade.parts, self.table.currentRow()
        is_part = 0 <= row < len(parts)
        self.add_button.setEnabled(len(parts) < MAX_PARTS)
        self.file_button.setEnabled(is_part)
        self.line_button.setEnabled(is_part and parts[row].data is not None)
        self.up_button.setEnabled(is_part and row > 0)
        self.down_button.setEnabled(is_part and row < len(parts) - 1)
        self.delete_button.setEnabled(is_part and len(parts) > 1)

    # ---------- Changes ----------

    def _use(self, cascade, row=None):
        """Use changed parts, and select a row. If they do not work, show why and keep the present ones."""
        self.parent().undo_history.begin_step()
        message = ""
        try:
            self._channel_menu().set_cascade(cascade)
        except ValueError as error:
            message = f"The parts were not changed.\n{error}"
        else:
            if row is not None:
                self.table.setCurrentCell(row, _NAME)
        self._fill(message)

    def _use_parts(self, parts, row=None):
        self._use(replace(self._channel_menu().cascade, parts=tuple(parts)), row)

    def _on_example(self, index):
        if index > 0:
            self._use(EXAMPLES[self.example_combo.itemText(index)], 0)
        else:
            self._fill()  # Shows the name of the present parts again.

    def _on_values(self):
        try:
            frequency, termination = float(self.frequency_edit.text()), float(self.termination_edit.text())
        except ValueError:
            self._fill()
            return
        self._use(replace(self._channel_menu().cascade, loss_frequency_ghz=frequency, termination_ohm=termination))

    def _on_item_changed(self, item):
        parts, row, text = list(self._channel_menu().cascade.parts), item.row(), item.text().strip()
        if item.column() == _NAME:
            name = "".join(c if c.isprintable() and c != "<" else "_" for c in text[:MAX_NAME])
            parts[row] = replace(parts[row], name=name or parts[row].name)
        else:
            heading, field, (low, high), _ = _COLUMNS[item.column() - 1]
            try:
                value = float(text)
            except ValueError:
                value = float("nan")
            if not low <= value <= high:
                self._fill(f"The parts were not changed.\n{heading} must be a number from {low:g} to {high:g}.")
                return
            parts[row] = replace(parts[row], **{field: round(value, 3)})
        self._use_parts(parts)

    def _on_add(self):
        parts, row = list(self._channel_menu().cascade.parts), self.table.currentRow() + 1
        parts.insert(row, Part("New Part", 1.0, delay_ps=100.0))
        self._use_parts(parts, row)

    def _on_delete(self):
        parts, row = list(self._channel_menu().cascade.parts), self.table.currentRow()
        del parts[row]
        self._use_parts(parts, min(row, len(parts) - 1))

    def _on_move(self, step):
        parts, row = list(self._channel_menu().cascade.parts), self.table.currentRow()
        parts[row], parts[row + step] = parts[row + step], parts[row]
        self._use_parts(parts, row + step)

    def _on_line(self):
        parts, row = list(self._channel_menu().cascade.parts), self.table.currentRow()
        old = parts[row]
        parts[row] = Part(old.name, 1.0, delay_ps=100.0, c_in_ff=old.c_in_ff, c_out_ff=old.c_out_ff)
        self._use_parts(parts)

    def _on_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load S-parameters", "", "Touchstone files (*.s2p *.s4p *.ts);;All files (*)")
        if path:
            self.load_file(path)

    def load_file(self, path):
        """Use a file for the selected part, or show why it does not work."""
        parts, row, name = list(self._channel_menu().cascade.parts), self.table.currentRow(), os.path.basename(path)
        try:
            parts[row] = use_file(parts[row], name, load_touchstone(path))
        except (OSError, ValueError) as error:
            self._fill(f"The parts were not changed.\n{name} cannot be used.\n{error}")
            return
        self._use_parts(parts)
