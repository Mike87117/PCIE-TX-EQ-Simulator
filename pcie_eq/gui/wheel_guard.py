"""Protection against changing a setting while scrolling past it."""

from PyQt5.QtCore import QEvent, QObject, Qt
from PyQt5.QtWidgets import QComboBox, QSlider

__all__ = ["WheelGuard"]


class WheelGuard(QObject):
    """
    Stops the mouse wheel from changing menus, and sliders that were not selected first.

    The wheel then scrolls the controls instead. An open menu list still scrolls.
    """

    def __init__(self, window):
        super().__init__(window)
        for control in (*window.findChildren(QComboBox), *window.findChildren(QSlider)):
            # Some widgets take the focus from the wheel, which would select them.
            control.setFocusPolicy(Qt.StrongFocus)
            control.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() != QEvent.Wheel or (isinstance(watched, QSlider) and watched.hasFocus()):
            return False
        event.ignore()  # Lets the event reach the scroll area.
        return True
