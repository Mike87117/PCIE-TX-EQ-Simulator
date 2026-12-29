"""The top of an analysis window: a question, its answer in one sentence, and how to read the picture below."""

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QStyledItemDelegate, QVBoxLayout, QWidget

from pcie_eq.gui import theme
from pcie_eq.gui.help_language import explanation_label, set_explanation, set_tip, translate
from pcie_eq.window_answers import BAD, GOOD, PLAIN, QUESTIONS, READINGS, WARNING, waiting_answer

__all__ = ["BAR_ROLE", "AnswerHead", "BarDelegate", "details_label"]

_COLORS = {
    GOOD: (theme.GOOD, "#e6f4ea"), WARNING: (theme.WORSENED, "#fff1e5"), BAD: (theme.ALERT, "#fdecea"),
    PLAIN: (theme.TEXT, "#f1f4f8"),
}
_EXAMPLE_NOTE = "The example replaces your settings in the main window. Undo brings them back."
_EXAMPLE_TIP = "Use settings that show something here. Undo in the main window brings yours back."
BAR_ROLE = Qt.UserRole + 200
_BAR_COLOR, _BAR_HEIGHT = QColor(80, 140, 230), 4


class AnswerHead(QWidget):
    """The answer stays gray while a new one is calculated, because it belongs to the settings before."""

    def __init__(self, main_window, name, is_pam4=False):
        super().__init__()
        self._answer, self._is_waiting, self._reading = waiting_answer(), False, READINGS[name]
        self.question_label = explanation_label(QUESTIONS[name])
        self.question_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.main_label, self.note_label = QLabel(), QLabel()
        for label in (self.main_label, self.note_label):
            label.setWordWrap(True)
        self.example_button = QPushButton("Show an Example")
        self.example_button.setAutoDefault(False)
        self.example_button.setStyleSheet(theme.MAIN_BUTTON_STYLE)
        set_tip(self.example_button, _EXAMPLE_TIP)
        show_example = main_window.window_example(name, is_pam4)
        self._has_example = show_example is not None
        if self._has_example:
            self.example_button.clicked.connect(show_example)
        self.box = QFrame()
        self.box.setObjectName("answer")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self.main_label)
        texts.addWidget(self.note_label)
        row = QHBoxLayout(self.box)
        row.setContentsMargins(11, 7, 11, 8)
        row.addLayout(texts, stretch=1)
        row.addWidget(self.example_button)
        self.reading_label = explanation_label(self._reading)
        self.reading_label.setStyleSheet(f"color: {theme.MUTED};")
        self.setup_label = explanation_label(main_window.window_setup(name))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for widget in (self.question_label, self.box, self.reading_label, self.setup_label):
            layout.addWidget(widget)
        self._show()

    def show_answer(self, answer):
        self._answer = answer
        self._show()

    def add_reading(self, *lines):
        """Explain also the marks that the picture has at present."""
        set_explanation(self.reading_label, "\n".join((self._reading, *lines)))

    def set_waiting(self, is_waiting):
        if is_waiting != self._is_waiting:
            self._is_waiting = is_waiting
            self._show()

    def on_language_changed(self):
        self._show()

    @property
    def answer(self):
        return self._answer

    def _show(self):
        answer = self._answer
        self.main_label.setText(answer.main.text(translate))
        has_example = answer.has_nothing and self._has_example
        notes = " ".join(note.text(translate) for note in answer.notes)
        self.note_label.setText(f"{notes}\n{translate(_EXAMPLE_NOTE)}" if has_example else notes)
        self.note_label.setVisible(bool(answer.notes) or has_example)
        self.example_button.setVisible(has_example)
        self.reading_label.setVisible(not answer.has_nothing)  # There is no picture.
        color, background = _COLORS[PLAIN if self._is_waiting else answer.state]
        self.main_label.setStyleSheet(
            f"font-size: 18px; font-weight: bold; color: {theme.MUTED if self._is_waiting else color};"
        )
        self.note_label.setStyleSheet(f"color: {theme.MUTED if self._is_waiting else theme.TEXT};")
        self.box.setStyleSheet(
            f"QFrame#answer {{ background: {background}; border: 1px solid #c4cad1; border-radius: 6px; }}"
        )


class BarDelegate(QStyledItemDelegate):
    """Draws a bar below the number of a cell. BAR_ROLE has its length, as a part of the longest one."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        length = index.data(BAR_ROLE)
        if length:
            cell = option.rect.adjusted(6, 0, -6, -2)
            painter.fillRect(cell.left(), cell.bottom() - _BAR_HEIGHT, round(cell.width() * length), _BAR_HEIGHT, _BAR_COLOR)


def details_label():
    """The numbers below the picture. They must not look as important as the answer."""
    label = QLabel()
    label.setStyleSheet(f"color: {theme.MUTED};")
    return label
