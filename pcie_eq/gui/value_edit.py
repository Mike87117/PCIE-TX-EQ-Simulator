"""Number box used next to every slider."""

import re

from PyQt5.QtCore import QEvent, QPoint, QTimer, pyqtSignal
from PyQt5.QtGui import QDoubleValidator, QKeySequence
from PyQt5.QtWidgets import QLineEdit, QToolTip

from pcie_eq.gui.help_language import set_tip, translate

__all__ = ["ValueEdit", "format_rms", "no_negative_zero"]


def no_negative_zero(text):
    """Write -0.000 as 0.000. A tap that is switched off can be stored as negative zero."""
    return re.sub(r"-(?=0(\.0*)?(?![\d.]))", "", text)


def format_rms(value):
    """Write noise or jitter with three decimals like its slider, or with four if a value lies between two steps."""
    text = f"{value:.4f}"
    return text.removesuffix("0")


class _RangeValidator(QDoubleValidator):
    """Corrects a rejected number. Qt would leave the text in the box without using it."""

    def fixup(self, text):
        edit = self.parent()
        try:
            value = float(text)
        except ValueError:
            return edit.shown
        if self.top() <= 0.0 < value:
            value = -value  # A forgotten minus sign, for example 0.1 for C-1.
        value = min(max(value, self.bottom()), self.top())
        corrected = f"{value:.{self.decimals()}f}"
        edit.explain(f"{text} was changed to {corrected}.\n{edit.range_text}")
        return corrected


class ValueEdit(QLineEdit):
    """
    A box that always ends up showing a value that is in use.

    committed is sent only when the finished text differs from the last value shown by the
    program. Clicking into a box and leaving it again therefore changes nothing.
    """

    committed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.shown = ""
        self.range_text = ""
        self._explanation = ""
        # Shown a moment later, because the focus change that ends an edit hides every tooltip.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show_explanation)
        self.editingFinished.connect(self._on_editing_finished)

    def set_range(self, bottom, top, decimals, reason=""):
        """reason is an optional sentence that says why the range ends there."""
        # The largest sampling phase is 0.96875, which the box shows as 0.969. That must be accepted too.
        top = round(top, decimals)
        self.setValidator(_RangeValidator(bottom, top, decimals, self))
        self.range_text = f"Allowed range: {bottom:g} to {top:g}" + (f"\n{reason}" if reason else "")
        set_tip(self, self.range_text)

    def show_value(self, text):
        """Show a value that is in use."""
        self.shown = no_negative_zero(text)
        self.setText(self.shown)

    def is_being_typed(self):
        return self.hasFocus() and self.isModified()

    def event(self, event):
        # While typing, undo works on the text. Afterwards it must reach the window's Undo.
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and not self.isModified():
            if event.matches(QKeySequence.Undo) or event.matches(QKeySequence.Redo):
                event.ignore()
                return False
        return super().event(event)

    def explain(self, text):
        self._explanation = text
        self._timer.start(0)

    def _show_explanation(self):
        if self.isVisible():
            QToolTip.showText(self.mapToGlobal(QPoint(0, self.height() // 2)), translate(self._explanation), self)

    def _on_editing_finished(self):
        self.setModified(False)
        if self.text() != self.shown:
            self.committed.emit()
