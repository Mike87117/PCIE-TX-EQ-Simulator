"""Shared setup of all tests."""

import sys

import pytest
from PyQt5 import sip
from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox

from pcie_eq.gui import help_language, settings_file

# Windows that are released after the application can crash Python. This keeps the application until the end.
_APPLICATION = QApplication.instance() or QApplication(sys.argv[:1])


def pytest_collection_modifyitems(items):
    """
    Start the slow tests of the guide early. With pytest-xdist, the other processes would wait for them at the end.

    They are far apart, because every process begins with a block of neighboring tests.
    """
    slow = [item for item in items if item.path.name == "test_user_guide.py" and "steps" in item.name]
    if len(items) > 1000:
        items[:] = [item for item in items if item not in slow]
        for index, item in enumerate(reversed(slow)):
            items.insert(400 * index, item)


@pytest.fixture(autouse=True)
def discard_unsaved_changes(monkeypatch):
    """Closing a changed window asks a question, which nobody would answer here."""
    monkeypatch.setattr(settings_file, "ask_to_save", lambda window: QMessageBox.Discard)


@pytest.fixture(autouse=True)
def english_explanations(monkeypatch, tmp_path):
    """Tests must not read or change the preferences of the user. The language is the same at the start of each."""
    path = str(tmp_path / "preferences.ini")
    monkeypatch.setattr(help_language, "_settings", lambda: QSettings(path, QSettings.IniFormat))
    help_language.set_language(help_language.ENGLISH)


@pytest.fixture(autouse=True)
def delete_main_windows():
    """
    Delete the windows of a test when it ends.

    Python would release them at a random later time. Events that arrive halfway through that, during
    another test, crash the plots.
    """
    yield
    for widget in QApplication.topLevelWidgets():
        if not sip.isdeleted(widget) and isinstance(widget, QMainWindow):
            sip.delete(widget)
