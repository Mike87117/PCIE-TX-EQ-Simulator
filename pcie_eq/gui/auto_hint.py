"""Marks an Auto button when its result no longer fits the other settings."""

from PyQt5.QtCore import QObject, QTimer

from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase
from pcie_eq.gui.constants import MAX_EYE_TRACES, SPB

__all__ = ["AutoHint", "build_auto_hints"]

# Wait for a pause, so that dragging a slider stays smooth.
_DELAY_MS = 200
_OUTDATED_STYLE = "background-color: #ffd54f; color: black;"


class AutoHint(QObject):
    """
    Remembers what an Auto button chose, and marks the button when it would now choose something else.

    current() returns the values in use and tune() the values that Auto would choose, both as
    tuples. Values that the user has changed by hand are never marked.
    """

    def __init__(self, button, outdated_text, current, tune):
        super().__init__(button)
        self._button = button
        self._text, self._tip = button.text(), button.toolTip()
        self._outdated_text = outdated_text
        self._current, self._tune = current, tune
        self.tuned = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DELAY_MS)
        self._timer.timeout.connect(self.check)

    def remember(self):
        """The values in use were just chosen automatically."""
        self.tuned = self._current()
        self._mark(None)

    def forget(self):
        self.tuned = None

    def schedule_check(self):
        if self.tuned is not None and self._current() == self.tuned:
            self._timer.start()
        else:
            self._timer.stop()
            self._mark(None)

    def check(self):
        better = self._tune()
        self._mark(None if better == self.tuned else better)

    def is_outdated(self):
        return self._button.text() == self._outdated_text

    def _mark(self, better):
        if better is None:
            if self.is_outdated():
                self._button.setText(self._text)
                self._button.setToolTip(self._tip)
                self._button.setStyleSheet("")
            return
        now, then = (" / ".join(f"{value + 0.0:.3f}" for value in values) for values in (better, self.tuned))
        self._button.setText(self._outdated_text)
        self._button.setToolTip(
            f"Other settings have changed since the last Auto. It would now choose\n{now} instead of {then}.\n"
            "Click to update."
        )
        self._button.setStyleSheet(_OUTDATED_STYLE)


def build_auto_hints(window):
    window.phase_hint = AutoHint(
        window.btn_auto_phase, "Auto !",
        lambda: (window.sampling_phase_current / SPB,),
        lambda: (auto_sampling_phase(window.nrz_config(MAX_EYE_TRACES)) / SPB,),
    )
    window.dfe_hint = AutoHint(
        window.btn_auto_dfe, "Auto DFE (outdated)",
        lambda: (window.dfe_tap1_current, window.dfe_tap2_current, window.dfe_tap3_current),
        lambda: tuple(auto_dfe_taps(window.nrz_config(MAX_EYE_TRACES))),
    )
    window.pam4_dfe_hint = AutoHint(
        window.btn_pam4_auto_dfe, "Auto DFE (outdated)",
        lambda: tuple(window.pam4_dfe_taps_current),
        lambda: tuple(auto_pam4_dfe_taps(window.pam4_config())),
    )
    window.auto_hints = (window.phase_hint, window.dfe_hint, window.pam4_dfe_hint)
