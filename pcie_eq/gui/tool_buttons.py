"""Buttons that do the same as an action of a menu, for the place where its function belongs."""

from PyQt5.QtWidgets import QPushButton, QSizePolicy

from pcie_eq.gui.help_language import english_tip, set_tip

__all__ = ["ToolButton"]


class ToolButton(QPushButton):
    """It has the name and the explanation of the action."""

    def __init__(self, action):
        super().__init__(action.text().replace("&", "").removesuffix("..."))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        set_tip(self, english_tip(action))
        self.clicked.connect(action.trigger)
