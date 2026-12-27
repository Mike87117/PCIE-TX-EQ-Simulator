"""Shows errors that nothing else handles. The packaged program has no console, so they would be invisible there."""

import sys
import threading
import time
import traceback

from PyQt5 import sip
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from pcie_eq.gui.help_language import translate

__all__ = ["ErrorReporter"]

TEXT = "Something went wrong, and the program could not finish the last action."
ADVICE = (
    "The plots and results may not match the settings. Change a setting to calculate them again. "
    "If this message comes back, save the settings and restart the program."
)
# A timer or a moving slider can repeat an error many times per second.
QUIET_SECONDS = 2.0


class ErrorReporter:
    """
    Opens a message for an unhandled error, for example in a button handler, after the previous hook has handled it.

    Only one message is open at a time. An error that keeps repeating is shown again only after a pause.
    """

    def __init__(self, window):
        self._window = window
        self._box = None
        self._last_seen = {}
        self._previous = sys.excepthook
        sys.excepthook = self._hook

    def remove(self):
        sys.excepthook = self._previous

    def _hook(self, kind, error, trace):
        self._previous(kind, error, trace)
        # Widgets belong to the main thread, and Ctrl+C in a console is not an error.
        if threading.current_thread() is threading.main_thread() and issubclass(kind, Exception):
            self._report(kind, error, trace)

    def _report(self, kind, error, trace):
        # The message of the same error can contain changing numbers, so its place identifies it.
        place = kind, *((frame.f_code, line) for frame, line in traceback.walk_tb(trace))
        now = time.monotonic()
        is_repeated = now - self._last_seen.get(place, -QUIET_SECONDS) < QUIET_SECONDS
        self._last_seen[place] = now
        if is_repeated or sip.isdeleted(self._window) or self._is_open():
            return
        # Behind an open modal dialog, nobody could close the message.
        self._box = box = QMessageBox(
            QMessageBox.Critical, "Unexpected Error", translate(TEXT), QMessageBox.Close,
            QApplication.activeModalWidget() or self._window,
        )
        box.setAttribute(Qt.WA_DeleteOnClose)  # Its parent would otherwise keep every closed message.
        box.setInformativeText(f"{translate(ADVICE)}\n\n{traceback.format_exception_only(kind, error)[-1].strip()}")
        box.setDetailedText("".join(traceback.format_exception(kind, error, trace)))
        box.open()  # Unlike exec_(), this does not hold up the code that called the failed handler.

    def _is_open(self):
        return self._box is not None and not sip.isdeleted(self._box) and self._box.isVisible()
