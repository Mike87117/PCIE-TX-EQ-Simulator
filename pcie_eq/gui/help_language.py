"""
Explanations in English or Chinese. The names of the controls stay English in both languages.

The program passes every explanation in English. It is translated when it is shown, so the language can change at
any time. A text without a translation stays English.
"""

import re

from PyQt5.QtCore import QLocale, QSettings, Qt
from PyQt5.QtWidgets import QAction, QApplication, QLabel, QTableWidget, QTableWidgetItem, QToolTip

from pcie_eq.gui.help_zh import CHINESE_TEXTS

__all__ = [
    "CHINESE", "ENGLISH", "english_tip", "explanation_label", "language", "link_label", "load_language",
    "preferences", "save_language", "set_explanation", "set_language", "set_tip", "translate",
]

ENGLISH, CHINESE = "en", "zh"
_TIP, _LABEL, _TEXT = "englishTip", "tipLabel", "englishText"
_TIP_ROLE = Qt.UserRole + 100
# A {} in a translated text stands for a number or a name.
_TEMPLATES = [
    (re.compile("(.+?)".join(map(re.escape, english.split("{}")))), chinese)
    for english, chinese in CHINESE_TEXTS.items() if "{}" in english
]

_language = ENGLISH


# ---------- Language ----------

def language():
    return _language


def set_language(name):
    """Use a language for all explanations, also for those that are already shown."""
    global _language
    _language = name
    for widget in QApplication.allWidgets():
        if widget.property(_TIP) is not None:
            widget.setToolTip(translate(widget.property(_TIP)))
        if widget.property(_TEXT) is not None:
            widget.setText(translate(widget.property(_TEXT)))
        if isinstance(widget, QTableWidget):
            for item in _table_items(widget):
                if item.data(_TIP_ROLE) is not None:
                    item.setToolTip(translate(item.data(_TIP_ROLE)))
        if widget.isWindow():
            for action in widget.findChildren(QAction):
                if action.property(_TIP) is not None:
                    action.setToolTip(translate(action.property(_TIP)))
        if hasattr(widget, "on_language_changed"):
            widget.on_language_changed()


def _settings():
    return QSettings(QSettings.IniFormat, QSettings.UserScope, "PCIE-TX-EQ-Simulator", "preferences")


def preferences():
    """What the program keeps for the next start. It belongs to the user, and not to a settings file."""
    return _settings()


def load_language():
    """Use the language from the last time. At first, it is the one of the computer."""
    default = CHINESE if QLocale.system().language() == QLocale.Chinese else ENGLISH
    saved = _settings().value("explanations", default)
    set_language(saved if saved in (ENGLISH, CHINESE) else default)


def save_language():
    _settings().setValue("explanations", _language)


def translate(text):
    """Return an English explanation in the current language."""
    if _language == ENGLISH or not text:
        return text
    whole = _translate(text)
    # Some explanations are put together from separate lines.
    return "\n".join(_translate(line) or line for line in text.split("\n")) if whole is None else whole


def _translate(text):
    if text in CHINESE_TEXTS:
        return CHINESE_TEXTS[text]
    for pattern, chinese in _TEMPLATES:
        found = pattern.fullmatch(text)
        if found:
            return chinese.format(*(CHINESE_TEXTS.get(part, part) for part in found.groups()))
    return None


# ---------- Widgets ----------

def set_tip(target, text):
    """Explain a widget, a menu action or a table item in a tooltip. The label of a widget gets the same one."""
    if isinstance(target, QTableWidgetItem):
        target.setData(_TIP_ROLE, text)
        target.setToolTip(translate(text))
        return
    target.setProperty(_TIP, text)
    target.setToolTip(translate(text))
    label = target.property(_LABEL)
    if label is not None:
        set_tip(label, text)


def english_tip(target):
    return target.property(_TIP) or ""


def link_label(label, control):
    """Give the label in front of a control the same tooltip, also when it changes later. Returns the label."""
    control.setProperty(_LABEL, label)
    set_tip(label, english_tip(control))
    return label


def explanation_label(text):
    """A label with an explanation that is always visible."""
    label = QLabel()
    set_explanation(label, text)
    label.setFont(QToolTip.font())  # The usual font has hardly readable Chinese characters on some computers.
    label.setWordWrap(True)
    return label


def set_explanation(label, text):
    """Show another explanation in a label."""
    label.setProperty(_TEXT, text)
    label.setText(translate(text))


def _table_items(table):
    cells = (table.item(row, column) for row in range(table.rowCount()) for column in range(table.columnCount()))
    headers = map(table.horizontalHeaderItem, range(table.columnCount()))
    return [item for item in (*cells, *headers) if item is not None]
