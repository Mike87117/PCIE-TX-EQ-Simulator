"""One of several choices as buttons next to each other, for few choices that should all be visible."""

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QWidget

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.theme import CHOICE_STYLE

__all__ = ["ChoiceButtons"]


class ChoiceButtons(QWidget):
    """Used like a QComboBox: it has the same methods and the same signal."""

    currentIndexChanged = pyqtSignal(int)

    def __init__(self, texts, tip):
        super().__init__()
        self.setStyleSheet(CHOICE_STYLE)
        self._index = 0
        self._group = QButtonGroup(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.buttons = [QPushButton(text) for text in texts]
        for index, button in enumerate(self.buttons):
            button.setCheckable(True)
            set_tip(button, tip)
            self._group.addButton(button, index)
            layout.addWidget(button)
            button.ensurePolished()
            button.setMinimumWidth(button.sizeHint().width())  # Its text would otherwise be cut off in a narrow window.
        self.buttons[0].setChecked(True)
        set_tip(self, tip)
        self._group.idClicked.connect(self.setCurrentIndex)

    def count(self):
        return len(self.buttons)

    def itemText(self, index):
        return self.buttons[index].text()

    def findText(self, text):
        return next((index for index, button in enumerate(self.buttons) if button.text() == text), -1)

    def currentIndex(self):
        return self._index

    def currentText(self):
        return self.itemText(self._index)

    def setCurrentText(self, text):
        index = self.findText(text)
        if index >= 0:
            self.setCurrentIndex(index)

    def setCurrentIndex(self, index):
        self.buttons[index].setChecked(True)
        if index != self._index:
            self._index = index
            self.currentIndexChanged.emit(index)
