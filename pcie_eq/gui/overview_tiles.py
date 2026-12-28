"""The stages of the link next to each other: the signal after each one, and below it what changes it the most."""

import pyqtgraph as pg
from PyQt5.QtCore import QEvent, Qt, pyqtSignal
from PyQt5.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget

from pcie_eq.gui.help_language import english_tip, link_label, set_explanation, set_tip
from pcie_eq.gui.theme import CHOICE_STYLE, MUTED, TEXT, TILE_STYLE

__all__ = ["Knob", "SettingKnob", "StageTile", "StepKnob", "make_knob_combo", "small_button"]

_VALUE_WIDTH = 58
_ROW_HEIGHT = 24
_OFF_COLOR, _REFERENCE_COLOR = (74, 80, 88), (125, 133, 144)


def small_button(text, tip, is_checkable=False):
    button = QPushButton(text)
    button.setCheckable(is_checkable)
    button.setStyleSheet(CHOICE_STYLE)
    button.setFixedHeight(_ROW_HEIGHT)
    button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    set_tip(button, tip)
    return button


def _name_label(name, control):
    label = QLabel(name)
    label.setFixedWidth(label.fontMetrics().horizontalAdvance("Preset") + 6)  # The longest name.
    return link_label(label, control)


def make_knob_combo(name, texts, tip):
    """Return a row with a menu, and the menu."""
    row, combo = QWidget(), QComboBox()
    combo.addItems(texts)
    set_tip(combo, tip)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(_name_label(name, combo))
    layout.addWidget(combo, stretch=1)
    row.setFixedHeight(_ROW_HEIGHT)
    return row, combo


class Knob(QWidget):
    """A slider with a name and a value, without a box for typing."""

    def __init__(self, name, tip):
        super().__init__()
        self.slider, self.value_label = QSlider(Qt.Horizontal), QLabel()
        self.slider.setMinimumWidth(40)
        set_tip(self.slider, tip)
        self.value_label.setFixedWidth(_VALUE_WIDTH)
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_name_label(name, self.slider))
        layout.addWidget(self.slider, stretch=1)
        layout.addWidget(self.value_label)
        self.setFixedHeight(_ROW_HEIGHT)

    def show_position(self, position, limits, text):
        """Show a value without a signal."""
        self.slider.blockSignals(True)
        try:
            self.slider.setRange(*limits)
            self.slider.setValue(position)
        finally:
            self.slider.blockSignals(False)
        self.value_label.setText(text)


class SettingKnob(Knob):
    """
    A second handle of a slider that is among all settings of its stage. Moving it moves the other one.

    text(position): The value to show. highest: The end of this slider, if the other one goes much further.
    """

    def __init__(self, name, source, text, highest=None):
        super().__init__(name, english_tip(source))
        self._source, self._text, self._highest = source, text, highest
        self.slider.sliderPressed.connect(lambda: source.setSliderDown(True))
        self.slider.valueChanged.connect(source.setValue)
        self.slider.sliderReleased.connect(lambda: source.setSliderDown(False))

    def follow(self):
        """Show the present value of the other slider."""
        source, end = self._source, self._source.maximum()
        limits = source.minimum(), end if self._highest is None else min(end, self._highest)
        self.show_position(source.value(), limits, self._text(source.value()))


class StepKnob(Knob):
    """A slider for a setting that has no slider with the same direction. moved has the new position."""

    moved = pyqtSignal(int)

    def __init__(self, name, tip, held):
        """held: A slider that counts as held while this one is."""
        super().__init__(name, tip)
        self.slider.sliderPressed.connect(lambda: held.setSliderDown(True))
        self.slider.valueChanged.connect(self.moved)
        self.slider.sliderReleased.connect(lambda: held.setSliderDown(False))


class StageTile(QFrame):
    """
    One stage: its name and result, what it does in a few words, the signal after it, and its main controls.

    clicked: The user wants to see it larger. A click on a control does not count.
    """

    clicked = pyqtSignal()

    def __init__(self, title, sentence, tip):
        super().__init__()
        self.setStyleSheet(TILE_STYLE)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.TabFocus)
        self.title_label, self.result_label, self.sentence_label = QLabel(title), QLabel(), QLabel()
        self.title_label.setObjectName("tileTitle")
        self.sentence_label.setObjectName("tileText")
        self.sentence_label.setMinimumWidth(1)
        set_explanation(self.sentence_label, sentence)
        for label in (self.title_label, self.sentence_label):
            set_tip(label, tip)
        header = QHBoxLayout()
        header.addWidget(self.title_label)
        header.addStretch()
        header.addWidget(self.result_label)

        self.plot = pg.PlotWidget()
        self.plot.setMinimumSize(120, 90)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        for side in ("left", "bottom"):
            self.plot.hideAxis(side)
        self.plot.viewport().installEventFilter(self)
        for widget in (self, self.plot.viewport()):
            widget.setCursor(Qt.PointingHandCursor)
        self.reference_curve = self.plot.plot(pen=pg.mkPen(_REFERENCE_COLOR, width=1, style=Qt.DashLine))
        self.curve = self.plot.plot()
        self.rows, self.buttons = QVBoxLayout(), QHBoxLayout()
        self.rows.setSpacing(2)
        self.buttons.setSpacing(4)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 5, 9, 7)
        layout.setSpacing(4)
        layout.addLayout(header)
        layout.addWidget(self.sentence_label)
        layout.addWidget(self.plot, stretch=1)
        layout.addLayout(self.rows)
        layout.addLayout(self.buttons)

    def add_text_row(self):
        """Return a label that is as high as a row with a control."""
        label = QLabel()
        label.setObjectName("tileText")
        label.setMinimumWidth(1)
        label.setFixedHeight(_ROW_HEIGHT)
        self.rows.addWidget(label)
        return label

    def add_sample_line(self):
        self.plot.addItem(pg.InfiniteLine(pos=1.0, pen=pg.mkPen((255, 255, 255, 130), style=Qt.DashLine)))

    def draw(self, x, y, x_range, end, color):
        """Show the signal, or in gray if color is None, because the stage is off."""
        self.curve.setPen(pg.mkPen(_OFF_COLOR if color is None else color, width=2 if len(x) < 2000 else 1))
        self.curve.setData(x, y, connect="finite")
        self.plot.setXRange(*x_range, padding=0)
        self.plot.setYRange(-end, end, padding=0)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self.clicked.emit()
        return False

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def set_selected(self, is_selected):
        """Mark the stage that the large plots show."""
        if self.property("selected") != is_selected:
            self.setProperty("selected", is_selected)
            self.style().unpolish(self)
            self.style().polish(self)

    def show_result(self, text, color=MUTED):
        self.result_label.setText(text)
        self.result_label.setStyleSheet(f"color: {color}; font-weight: bold;" if color != TEXT else "")
