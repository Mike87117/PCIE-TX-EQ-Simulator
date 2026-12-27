"""An error that nothing handles must be visible, also without a console."""

import sys
import threading

import pytest
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QMainWindow, QMessageBox, QPushButton

import main
from pcie_eq.gui import error_dialog, help_language
from pcie_eq.gui.error_dialog import ErrorReporter


class MessageBox(QMessageBox):
    """QMessageBox asks for the native window when it is shown. The offscreen platform has none, and crashes."""

    def showEvent(self, event):
        QDialog.showEvent(self, event)


@pytest.fixture(autouse=True)
def boxes_without_native_window(monkeypatch):
    monkeypatch.setattr(error_dialog, "QMessageBox", MessageBox)


@pytest.fixture
def window():
    win = QMainWindow()
    win.show()
    return win


@pytest.fixture
def printed(monkeypatch):
    """The errors that reach the hook from before, which prints them."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, error, trace: errors.append(error))
    return errors


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(error_dialog.time, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def reporter(window, printed):
    reporter = ErrorReporter(window)
    yield reporter
    reporter.remove()


def _fail(error):
    raise error


def _other_fail(error):
    raise error


def _report(function, error):
    try:
        function(error)
    except BaseException:
        sys.excepthook(*sys.exc_info())


def _boxes():
    return [box for box in QApplication.topLevelWidgets() if isinstance(box, QMessageBox) and box.isVisible()]


def _close_box():
    [box] = _boxes()
    box.button(QMessageBox.Close).click()


def test_error_in_a_button_handler_is_shown(window, printed, reporter):
    button = QPushButton(window)
    button.clicked.connect(lambda: _fail(ValueError("bad value")))
    button.click()  # Returns although the message is open.
    [box] = _boxes()
    assert box.parent() is window
    assert "ValueError: bad value" in box.informativeText()
    assert "Traceback" in box.detailedText() and "in _fail" in box.detailedText()
    assert [str(error) for error in printed] == ["bad value"]


def test_only_one_message_is_open(printed, reporter, clock):
    _report(_fail, ValueError("first"))
    _report(_other_fail, ValueError("second"))
    [box] = _boxes()
    assert "first" in box.informativeText()
    assert len(printed) == 2


def test_repeating_error_does_not_come_back_until_it_pauses(reporter, clock):
    _report(_fail, ValueError("value 1"))
    _close_box()
    for number in range(20):  # Together much longer than the pause.
        clock[0] += 0.5
        _report(_fail, ValueError(f"value {number}"))
    assert not _boxes()
    _report(_other_fail, ValueError("another place"))
    assert "another place" in _boxes()[0].informativeText()
    _close_box()
    clock[0] += error_dialog.QUIET_SECONDS
    _report(_fail, ValueError("again"))
    assert "again" in _boxes()[0].informativeText()


def test_closed_messages_are_deleted(window, reporter, clock):
    for number in range(3):
        clock[0] += error_dialog.QUIET_SECONDS
        _report(_fail, ValueError(f"number {number}"))
        _close_box()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not window.findChildren(QMessageBox) and not reporter._is_open()


def test_message_follows_the_language(reporter):
    help_language.set_language(help_language.CHINESE)
    _report(_fail, ValueError("bad value"))
    [box] = _boxes()
    assert "發生錯誤" in box.text() and "重新啟動" in box.informativeText()
    assert "ValueError: bad value" in box.informativeText()


def test_failing_timer_leaves_the_program_usable(window, printed, reporter):
    timer = QTimer(window)
    timer.timeout.connect(lambda: _fail(ValueError("timer")))
    timer.start(5)
    QTest.qWait(100)
    _close_box()
    QTest.qWait(100)
    timer.stop()
    assert len(printed) > 2
    assert not _boxes()


def test_message_belongs_to_an_open_modal_dialog(window, reporter):
    dialog = QDialog(window)
    dialog.open()
    _report(_fail, ValueError("in a dialog"))
    assert _boxes()[0].parent() is dialog
    # Deleting the dialog also deletes the message, and the next error must still be shown.
    sip.delete(dialog)
    _report(_other_fail, ValueError("next"))
    assert _boxes()[0].parent() is window


def test_no_message_for_ctrl_c_another_thread_or_a_deleted_window(window, printed, reporter):
    _report(_fail, KeyboardInterrupt())
    thread = threading.Thread(target=_report, args=(_fail, ValueError("thread")))
    thread.start()
    thread.join()
    sip.delete(window)
    _report(_other_fail, ValueError("late"))
    assert not _boxes()
    assert len(printed) == 3


def test_program_shows_errors_while_it_runs(monkeypatch):
    before, shown = sys.excepthook, []

    class Application:
        """Stands in for a new application, because only one can exist."""

        def __init__(self, _):
            pass

        def exec_(self):
            _report(_fail, ValueError("while running"))
            shown.extend(box.informativeText() for box in _boxes())
            return 0

    monkeypatch.setattr(main, "QApplication", Application)
    monkeypatch.setattr(main, "enable_display_scaling", lambda: None)
    with pytest.raises(SystemExit):
        main.main()
    assert len(shown) == 1 and "while running" in shown[0]
    assert sys.excepthook == before
