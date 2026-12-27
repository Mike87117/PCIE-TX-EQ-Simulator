"""Panel with the eight values below the plots."""

from PyQt5.QtCore import QEvent
from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QWidget

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.value_edit import no_negative_zero

__all__ = ["StatusPanel"]

ROWS, COLUMNS = 2, 4
LABEL_PX, VALUE_PX, SMALLEST_PX = 13, 16, 10
NORMAL_COLOR, ALERT_COLOR = "#111", "#c62828"
_COLUMN_GAP, _LABEL_GAP, _SIDE_MARGIN = 12, 4, 8


class StatusPanel(QFrame):
    """
    A grid of label and value pairs in items[(row, column)].

    The text becomes smaller when the panel is too narrow for it. It must not widen the window
    instead, because the window could then become larger than a small screen.
    """

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(90)
        self.setMaximumHeight(110)
        self.setMinimumWidth(1)  # Replaces the minimum of the layout, which is the full text width.
        self.setStyleSheet("""
            QFrame {
                border: 1px solid #c0c0c0;
                border-radius: 4px;
                background-color: #f9f9f9;
            }
        """)
        grid = QGridLayout(self)
        grid.setContentsMargins(_SIDE_MARGIN, 4, _SIDE_MARGIN, 4)
        grid.setSpacing(4)
        grid.setHorizontalSpacing(_COLUMN_GAP)
        self.items = {}
        for row in range(ROWS):
            for column in range(COLUMNS):
                container = QWidget()
                pair = QHBoxLayout(container)
                pair.setContentsMargins(0, 0, 0, 0)
                pair.setSpacing(_LABEL_GAP)
                label, value = QLabel(), QLabel()
                pair.addWidget(label)
                pair.addWidget(value)
                pair.addStretch()
                grid.addWidget(container, row, column)
                self.items[(row, column)] = (label, value)
        self._value_px = None
        self._alerts = set()
        self._use_size(VALUE_PX)

    def set_text(self, position, label_text, value_text, tips):
        """Show a label and its value with the tip of this label, or hide both if there is no label."""
        label, value = self.items[position]
        for widget, text in ((label, label_text), (value, no_negative_zero(value_text))):
            widget.setVisible(bool(label_text))
            if label_text:
                widget.setText(text)
        # The label, and a value without its own tip, let the tip of their container through.
        set_tip(label.parentWidget(), tips.get(label_text, ""))

    def set_alert(self, position, is_alert):
        """Show the value at (row, column) in red, or normally again."""
        if is_alert != (position in self._alerts):
            self._alerts ^= {position}
            self._style(position)

    def event(self, event):
        # A LayoutRequest arrives after a text has changed.
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self._fit()
        return super().event(event)

    def _fit(self):
        sizes = range(VALUE_PX, SMALLEST_PX - 1, -1)
        self._use_size(next((px for px in sizes if self._needed_width(px) <= self.width()), SMALLEST_PX))

    @staticmethod
    def _label_px(value_px):
        return min(LABEL_PX, value_px)

    def _needed_width(self, value_px):
        label_font, value_font = QFont(self.font()), QFont(self.font())
        label_font.setPixelSize(self._label_px(value_px))
        value_font.setPixelSize(value_px)
        value_font.setBold(True)
        # size() rounds up like the labels do. With display scaling, horizontalAdvance() is 1 pixel short.
        label_size, value_size = QFontMetrics(label_font).size, QFontMetrics(value_font).size
        columns = [0] * COLUMNS
        for (_, column), (label, value) in self.items.items():
            if not label.isHidden():
                width = label_size(0, label.text()).width() + value_size(0, value.text()).width() + _LABEL_GAP
                columns[column] = max(columns[column], width)
        return sum(columns) + (COLUMNS - 1) * _COLUMN_GAP + 2 * _SIDE_MARGIN + 2

    def _use_size(self, value_px):
        if value_px == self._value_px:
            return
        self._value_px = value_px
        for position in self.items:
            self._style(position)

    def _style(self, position):
        label, value = self.items[position]
        plain = "border: none; background: transparent;"
        color = ALERT_COLOR if position in self._alerts else NORMAL_COLOR
        label.setStyleSheet(f"font-size: {self._label_px(self._value_px)}px; color: #555; {plain}")
        value.setStyleSheet(f"font-size: {self._value_px}px; font-weight: bold; color: {color}; {plain}")
