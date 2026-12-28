"""
The signal path as a row of stages, and the controls of the selected stage below it.

A stage can be pinned. Its controls then stay visible while another stage is selected.
"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from pcie_eq.gui.help_language import preferences, set_tip
from pcie_eq.gui.theme import CHOICE_STYLE, PANEL_STYLE, STAGE_STYLE
from pcie_eq.help_texts import PIN_TIP

__all__ = ["SignalChain", "StageButton", "StagePanel"]


class _Summary(QLabel):
    """One line that is cut off with dots, instead of widening the window."""

    def __init__(self):
        super().__init__()
        self.setObjectName("summary")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.full_text = ""

    def show_text(self, text):
        self.full_text = text
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        self.setText(self.fontMetrics().elidedText(self.full_text, Qt.ElideRight, self.width()))


class StageButton(QPushButton):
    """The name of a stage, with its present setting below it."""

    def __init__(self, title, tip):
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(title)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        set_tip(self, tip)
        self.title_label, self.summary = QLabel(title), _Summary()
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(1)
        for label in (self.title_label, self.summary):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(label)

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()

    def set_marked(self, is_marked):
        """Mark the setting like an Auto button that should be pressed. The button itself may be hidden."""
        self.summary.setProperty("marked", is_marked)
        self.summary.style().unpolish(self.summary)
        self.summary.style().polish(self.summary)


class StagePanel(QFrame):
    """The controls of a stage. They are added to rows."""

    pinned = pyqtSignal()

    def __init__(self, title, parent):
        super().__init__(parent)
        self.setStyleSheet(PANEL_STYLE)
        title_label = QLabel(title)
        title_label.setObjectName("panelTitle")
        self.pin_button = QPushButton("Pin")
        self.pin_button.setCheckable(True)
        self.pin_button.setStyleSheet(CHOICE_STYLE)
        set_tip(self.pin_button, PIN_TIP)
        self.pin_button.toggled.connect(lambda _checked: self.pinned.emit())
        header = QHBoxLayout()
        header.addWidget(title_label)
        header.addStretch()
        header.addWidget(self.pin_button)
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(9, 6, 9, 8)
        self.rows.setSpacing(6)
        self.rows.addLayout(header)

    def add_tools(self, buttons):
        """Put the analysis functions of this stage in a row at the lower end. The controls stay together at the top."""
        self.rows.addStretch()
        row = QHBoxLayout()
        for button in buttons:
            row.addWidget(button)
        self.rows.addLayout(row)


class SignalChain(QWidget):
    """
    The row of stages. It also owns their panels, which the tab places somewhere else.

    stages: (key, title, explanation) of each stage, in the order of the signal.
    preference: Name under which the pinned stages are kept for the next start.
    """

    stage_selected = pyqtSignal(str)
    panels_changed = pyqtSignal()  # Others are visible now.

    def __init__(self, stages, preference):
        super().__init__()
        self.setStyleSheet(STAGE_STYLE)
        self._preference = preference
        self._group = QButtonGroup(self)
        self.buttons, self.panels = {}, {}
        self._row = row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        pinned = preferences().value(preference, "").split(",")
        for index, (key, title, tip) in enumerate(stages):
            if index:
                row.addWidget(QLabel("→"))
            button, panel = StageButton(title, tip), StagePanel(title, self)
            self._group.addButton(button)
            row.addWidget(button, stretch=1)
            panel.pin_button.setChecked(key in pinned)
            panel.pinned.connect(self._on_pinned)
            button.toggled.connect(lambda is_checked, key=key: self._on_toggled(key, is_checked))
            self.buttons[key], self.panels[key] = button, panel
        self.select(stages[0][0])

    def add_button(self, button):
        """Put a button that belongs to the whole tab behind the last stage."""
        self._row.addSpacing(4)
        self._row.addWidget(button)

    def selected(self):
        return next(key for key, button in self.buttons.items() if button.isChecked())

    def select(self, key):
        self.buttons[key].setChecked(True)

    def show_summary(self, key, text):
        self.buttons[key].summary.show_text(text)

    def summary(self, key):
        return self.buttons[key].summary.full_text

    def set_marked(self, key, is_marked):
        self.buttons[key].set_marked(is_marked)

    def _on_toggled(self, key, is_checked):
        self._update_panels()
        if is_checked:
            self.stage_selected.emit(key)

    def _on_pinned(self):
        pinned = [key for key, panel in self.panels.items() if panel.pin_button.isChecked()]
        preferences().setValue(self._preference, ",".join(pinned))
        self._update_panels()

    def _update_panels(self):
        """Hide first. Too many visible panels would make the controls taller for a moment."""
        visible = {key: self.buttons[key].isChecked() or self.panels[key].pin_button.isChecked() for key in self.panels}
        for key in sorted(visible, key=visible.get):
            self.panels[key].setVisible(visible[key])
        self.panels_changed.emit()
