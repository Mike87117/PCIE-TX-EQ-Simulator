"""Shared setup of all tests."""

import sys

from PyQt5.QtWidgets import QApplication

# Windows that are released after the application can crash Python. This keeps the application until the end.
_APPLICATION = QApplication.instance() or QApplication(sys.argv[:1])
