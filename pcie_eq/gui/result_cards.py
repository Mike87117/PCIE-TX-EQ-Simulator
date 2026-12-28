"""The measured results of the whole link, large enough to be seen first, and its analysis functions."""

from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.theme import ALERT, CARD_STYLE, PANEL_STYLE, TEXT
from pcie_eq.result_texts import no_negative_zero

__all__ = ["LinkPanel", "ResultCard", "ResultCards"]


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
            self.value_label.setStyleSheet(
                f"font-size: 20px; font-weight: bold; color: {ALERT if is_alert else TEXT}; background: transparent;"
            )


class ResultCards(QWidget):
    """The cards below each other. A result without a value is hidden."""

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
        """Show a result. None hides it."""
        card = self.cards[name]
        card.value_label.setText(no_negative_zero(text or ""))
        card.set_alert(is_alert and text is not None)
        card.setVisible(text is not None)


class LinkPanel(QFrame):
    """The results and the analysis functions of the whole link, in the style of the panel of a stage."""

    def __init__(self, cards, tools):
        super().__init__()
        self.setStyleSheet(PANEL_STYLE)
        title = QLabel("Whole Link")
        title.setObjectName("panelTitle")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 9, 9, 8)
        layout.setSpacing(4)
        layout.addWidget(title)
        layout.addWidget(cards)
        layout.addStretch()
        layout.addWidget(tools)
