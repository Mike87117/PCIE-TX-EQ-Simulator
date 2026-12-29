"""Writes files so that a failure does not damage an older file."""

import os

from PyQt5.QtCore import QIODevice, QSaveFile

__all__ = ["write_safely"]


def write_safely(path, text):
    """Write a text file, or raise OSError. An existing file is replaced only after everything is written."""
    file, data = QSaveFile(os.fspath(path)), text.encode("utf-8")
    if not file.open(QIODevice.WriteOnly) or file.write(data) != len(data) or not file.commit():
        raise OSError(file.errorString())
