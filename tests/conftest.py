"""Shared setup of all tests."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PyQt5 import sip
from PyQt5.QtCore import QSettings
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox

from pcie_eq.gui import help_language, overview_plots, settings_file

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


@pytest.fixture
def own_border_worker(monkeypatch):
    """The border of the eye must not wait for the borders that earlier tests have asked for and no longer need."""
    worker = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(overview_plots, "_WORKER", worker)
    yield
    worker.shutdown(wait=False, cancel_futures=True)


def wait_for_border(page):
    """Wait until the border of the eye is drawn. The time is only a limit for a mistake, because a CI computer can be slow."""
    end = time.monotonic() + 120
    while page.contour_finder.is_busy():
        assert time.monotonic() < end, "The border was not found."
        QTest.qWait(10)


# ---------- Channel files for the web page ----------

def as_upload(path):
    """Return what the page gives Python for a chosen file."""
    return {"name": path.name, "path": str(path)}


@pytest.fixture
def csv_file(tmp_path):
    path = tmp_path / "echo.csv"
    path.write_text("weight\n" + "0.0\n" * 20 + "0.5\n0.3\n0.1\n" + "0.0\n" * 70 + "0.08\n")
    return as_upload(path)


@pytest.fixture
def s2p_file(tmp_path):
    """Loss that grows with the square root of frequency, 5 dB at 8 GHz, up to 60 GHz."""
    ghz = np.arange(1, 1501) * 0.04
    loss = 5 * np.sqrt(ghz / 8)
    phase = np.degrees(-loss / 8.686) - 360 * ghz * 1.5
    path = tmp_path / "line.s2p"
    path.write_text("# GHz S DB R 50\n" + "\n".join(
        f"{f:.2f} -30 0 {-a:.6f} {p % 360:.6f} -90 0 -30 0" for f, a, p in zip(ghz, loss, phase)
    ))
    return as_upload(path)


@pytest.fixture
def s4p_file(tmp_path):
    """Two lines, 1→3 and 2→4."""
    ghz = np.arange(1, 1501) * 0.04
    loss = 5 * np.sqrt(ghz / 8)
    rows = []
    for f, value in zip(ghz, 10 ** (-loss / 20) * np.exp(-1j * (loss / 8.686 + 2 * np.pi * ghz * 1.5))):
        # A part of the signal goes to the other line, so that the other port pairs also give a channel.
        t, near, zero = f"{value.real:.8f} {value.imag:.8f}", f"{value.real / 5:.8f} {value.imag / 5:.8f}", "0 0"
        rows += [f"{f:.2f} {zero} {near} {t} {zero}", f"{near} {zero} {zero} {t}",
                 f"{t} {zero} {zero} {near}", f"{zero} {t} {near} {zero}"]
    path = tmp_path / "pair.s4p"
    path.write_text("# GHz S RI R 50\n" + "\n".join(rows))
    return as_upload(path)
