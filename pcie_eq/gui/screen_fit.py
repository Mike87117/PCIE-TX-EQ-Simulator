"""Display scaling, a readable font, and window sizes that fit on the screen."""

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QApplication, QStyle, QToolTip

__all__ = ["center_on_screen", "enable_display_scaling", "resize_within_screen", "use_interface_font"]

# Window borders, and some space so that the window does not look maximized.
_BORDER = 16


def enable_display_scaling():
    """
    Scale the whole window with the Windows display setting. Call before creating QApplication.

    Without this only the text grows, and it no longer fits its labels and buttons. PassThrough
    keeps settings such as 150% exact, because Qt would otherwise round them to 200%.
    """
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def use_interface_font():
    """
    Use the font of the Windows interface everywhere. Call after creating QApplication.

    Qt would otherwise use an old font for most controls. In Chinese Windows this is PMingLiU, whose thin letters
    touch each other at a display scaling of 100%. Tooltips already have the font of the interface.
    """
    QApplication.setFont(QToolTip.font())


def resize_within_screen(window, width, height, screen=None):
    """Use the given size, or less when the screen is smaller."""
    available = (screen or window.screen()).availableGeometry()
    title_bar = window.style().pixelMetric(QStyle.PM_TitleBarHeight)
    window.resize(QSize(width, height).boundedTo(available.size() - QSize(_BORDER, title_bar + _BORDER)))


def center_on_screen(window):
    """Windows would otherwise place the window lower each time, partly below the screen."""
    available = window.screen().availableGeometry()
    title_bar = window.style().pixelMetric(QStyle.PM_TitleBarHeight)
    window.move(
        available.x() + (available.width() - window.width() - _BORDER // 2) // 2,
        available.y() + max(0, (available.height() - window.height() - title_bar - _BORDER // 2) // 2),
    )
