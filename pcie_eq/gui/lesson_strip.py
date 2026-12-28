"""One line above the plots with a short lesson: a question, one thing to do, and what it shows."""

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy

from pcie_eq.gui.help_language import set_tip, translate
from pcie_eq.gui.overview_tiles import small_button
from pcie_eq.gui.theme import LESSON_STYLE
from pcie_eq.overview_texts import LESSON_TIPS

__all__ = ["LessonStrip"]


class LessonStrip(QFrame):
    """started has the lesson whose settings should be used. closed: The user has finished or has had enough."""

    started = pyqtSignal(object)
    closed = pyqtSignal()

    def __init__(self, lessons):
        super().__init__()
        self.lessons = lessons
        self.setStyleSheet(LESSON_STYLE)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # is_paused: An example has replaced the settings of the lesson.
        self.index, self.is_done, self.is_finished, self.is_paused = 0, False, False, False
        self.label = QLabel()
        self.label.setMinimumWidth(1)
        self.back_button, self.next_button, self.close_button = (
            small_button(name, LESSON_TIPS[name]) for name in ("Back", "Next", "Free Mode")
        )
        self.back_button.clicked.connect(lambda: self.go(self.index - 1))
        self.next_button.clicked.connect(lambda: self.go(self.index + 1))
        self.close_button.clicked.connect(self.closed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.addWidget(self.label, stretch=1)
        for button in (self.back_button, self.next_button, self.close_button):
            button.setFixedWidth(button.sizeHint().width() + 8)
            layout.addWidget(button)
        self.show_text()

    @property
    def lesson(self):
        return self.lessons[self.index]

    def go(self, index):
        """Begin a lesson with its settings. After the last one, the strip closes."""
        if index >= len(self.lessons):
            self.is_finished = True
            self.closed.emit()
            return
        self.index, self.is_done, self.is_finished, self.is_paused = index, False, False, False
        self.started.emit(self.lesson)
        self.show_text()

    def follow(self, situation):
        """See whether the task is done. It stays done, so that the user can go on trying."""
        if not self.is_paused and not self.is_done and self.lesson.is_done(situation):
            self.is_done = True
            self.show_text()

    def show_text(self):
        lesson = self.lesson
        text = f"✓ {translate(lesson.result)}" if self.is_done else translate(lesson.task)
        self.label.setText(f"{self.index + 1} / {len(self.lessons)} &nbsp; <b>{translate(lesson.title)}</b> &nbsp; {text}")
        self.label.setToolTip(f"{translate(lesson.task)}\n{translate(lesson.result)}" if self.is_done else "")
        self.back_button.setEnabled(self.index > 0)
        is_last = self.index == len(self.lessons) - 1
        self.next_button.setText("Finish" if is_last else "Next")
        set_tip(self.next_button, LESSON_TIPS["Finish" if is_last else "Next"])
        self.setProperty("done", self.is_done)
        self.style().unpolish(self)
        self.style().polish(self)
