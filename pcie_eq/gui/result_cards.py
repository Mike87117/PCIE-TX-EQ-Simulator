"""The measured results of the whole link, large enough to be seen first, and its analysis functions."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.theme import ALERT, CARD_STYLE, GOOD, MUTED, PANEL_STYLE, TEXT, WORSENED
from pcie_eq.help_texts import LINK_EYE_TIP
from pcie_eq.link_result import BETTER, SAME, WORSE
from pcie_eq.result_texts import no_negative_zero

__all__ = ["LinkPanel", "ResultCard", "ResultCards"]

_TREND_COLORS = {BETTER: GOOD, WORSE: WORSENED, SAME: MUTED}


def _set_color(label, color, size=None):
    font = f"font-size: {size}px; font-weight: bold; " if size else ""
    label.setStyleSheet(f"{font}color: {color}; background: transparent;")


class ResultCard(QFrame):
    """A name, and its value at the other end of the line."""

    def __init__(self, name, tip):
        super().__init__()
        self.name_label, self.value_label = QLabel(name), QLabel()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 1)
        layout.addWidget(self.name_label)
        layout.addStretch()
        layout.addWidget(self.value_label)
        set_tip(self, tip)  # The labels let the tip of the card through.
        self._is_alert = None
        self.set_alert(False)

    def set_alert(self, is_alert):
        """Show the value in red, or normally again."""
        if is_alert != self._is_alert:
            self._is_alert = is_alert
            _set_color(self.value_label, ALERT if is_alert else TEXT, 14)


class ResultCards(QWidget):
    """The cards below each other."""

    def __init__(self, tips):
        super().__init__()
        self.setStyleSheet(CARD_STYLE)
        self.setMinimumWidth(1)  # A long value must not widen the window.
        self.cards = {name: ResultCard(name, tip) for name, tip in tips.items()}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for card in self.cards.values():
            layout.addWidget(card)

    def show_value(self, name, text, is_alert=False):
        card = self.cards[name]
        card.value_label.setText(no_negative_zero(text))
        card.set_alert(is_alert)


class _MainResult(QWidget):
    """The one number that says how good the link is, how the last change moved it, and a note."""

    def __init__(self, name):
        super().__init__()
        self.setMinimumWidth(1)
        self.name_label, self.value_label, self.change_label, self.note_label = (QLabel() for _ in range(4))
        self.name_label.setText(name)
        _set_color(self.name_label, MUTED)
        value_row = QHBoxLayout()
        value_row.setSpacing(8)
        value_row.addWidget(self.value_label)
        value_row.addWidget(self.change_label, alignment=Qt.AlignBottom)
        value_row.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.name_label)
        layout.addLayout(value_row)
        layout.addWidget(self.note_label)
        set_tip(self, LINK_EYE_TIP)

    def show_text(self, text):
        for label, content in (
            (self.value_label, text.value), (self.change_label, text.change), (self.note_label, text.note),
        ):
            label.setText(no_negative_zero(content))
        _set_color(self.value_label, ALERT if text.is_alert else TEXT, 24)
        _set_color(self.change_label, _TREND_COLORS[text.trend], 13)
        _set_color(self.note_label, MUTED if text.change else _TREND_COLORS[text.trend])


class LinkPanel(QFrame):
    """The results and the analysis functions of the whole link, in the style of the panel of a stage."""

    def __init__(self, name, cards, tools):
        super().__init__()
        self.setStyleSheet(PANEL_STYLE)
        title = QLabel("Whole Link")
        title.setObjectName("panelTitle")
        self.stage_label = QLabel()
        _set_color(self.stage_label, MUTED)
        set_tip(self.stage_label, LINK_EYE_TIP)
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.stage_label)
        self.main = _MainResult(name)
        results = QHBoxLayout()
        results.setSpacing(16)
        results.addWidget(self.main, stretch=1)
        results.addWidget(cards, stretch=1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 7, 9, 8)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addLayout(results)
        layout.addWidget(tools)

    def show_result(self, stage, text):
        """Show a LinkText that was measured after this stage."""
        self.stage_label.setText(f"Measured after {stage}")
        self.main.show_text(text)
