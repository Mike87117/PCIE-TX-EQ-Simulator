"""Shared setup of all tests."""

import sys

import pytest
from PyQt5 import sip
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox

from pcie_eq.gui import settings_file

# Windows that are released after the application can crash Python. This keeps the application until the end.
_APPLICATION = QApplication.instance() or QApplication(sys.argv[:1])


@pytest.fixture(autouse=True)
def discard_unsaved_changes(monkeypatch):
    """Closing a changed window asks a question, which nobody would answer here."""
    monkeypatch.setattr(settings_file, "ask_to_save", lambda window: QMessageBox.Discard)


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
