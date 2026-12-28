"""Marks an Auto button when it should be pressed."""

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from pcie_eq.auto_advice import (
    MARKED_COLOR, MARKED_DFE, MARKED_PHASE, MORE_TAPS_ADVICE, describe_outdated, phase_advice,
)
from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import english_tip, set_tip
from pcie_eq.link_result import last_stage

__all__ = ["AutoHint", "build_auto_hints"]

# Wait for a pause, so that dragging a slider stays smooth.
_DELAY_MS = 200
_MARKED_STYLE = f"background-color: rgb{MARKED_COLOR}; color: black;"


class AutoHint(QObject):
    """
    Remembers what an Auto button chose, and marks the button when it would now choose something else.

    current() returns the values in use and tune() the values that Auto would choose, both as
    tuples. Values that the user has chosen by hand are marked only if advise(better) returns a
    reason for it. Without advise they are never marked.
    """

    marked = pyqtSignal()  # Also when the mark is removed.

    def __init__(self, button, marked_text, current, tune, advise=None):
        super().__init__(button)
        self._button = button
        self._text, self._tip = button.text(), english_tip(button)
        self._marked_text = marked_text
        self.current, self.tune, self._advise = current, tune, advise
        self.tuned = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DELAY_MS)
        self._timer.timeout.connect(self.check)

    def remember(self):
        """The values in use were just chosen automatically."""
        self.tuned = self.current()
        self._mark(None)

    def forget(self):
        self.tuned = None

    def schedule_check(self):
        if self._advise is not None or self.is_auto_result():
            self._timer.start()
        else:
            self._timer.stop()
            self._mark(None)

    def check(self):
        better = self.tune()
        if better == self.current():
            self._mark(None)
        elif self.is_auto_result():
            self._mark(describe_outdated(better, self.tuned))
        else:
            self._mark(self._advise(better) if self._advise is not None else None)

    def is_marked(self):
        return self._button.text() == self._marked_text

    def is_auto_result(self):
        return self.tuned is not None and self.current() == self.tuned

    def _mark(self, reason):
        if reason is None:
            if self.is_marked():
                self._button.setText(self._text)
                set_tip(self._button, self._tip)
                self._button.setStyleSheet("")
                self.marked.emit()
            return
        self._button.setText(self._marked_text)
        set_tip(self._button, reason)
        self._button.setStyleSheet(_MARKED_STYLE)
        self.marked.emit()


def _phase_advice(window, better):
    return phase_advice(window.nrz_config(), last_stage(window.nrz_config()) == "DFE", round(better[0] * SPB))


def _more_taps_advice(window, better):
    """The PAM4 taps without a slider are never chosen by hand, so they should always fit."""
    return None if tuple(window.pam4_dfe_taps_current[3:]) == better[3:] else MORE_TAPS_ADVICE


def build_auto_hints(window):
    window.phase_hint = AutoHint(
        window.btn_auto_phase, MARKED_PHASE,
        lambda: (window.sampling_phase_current / SPB,),
        lambda: (auto_sampling_phase(window.nrz_config(), last_stage(window.nrz_config())) / SPB,),
        lambda better: _phase_advice(window, better),
    )
    window.dfe_hint = AutoHint(
        window.btn_auto_dfe, MARKED_DFE,
        lambda: (window.dfe_tap1_current, window.dfe_tap2_current, window.dfe_tap3_current),
        lambda: tuple(auto_dfe_taps(window.nrz_config())),
    )
    window.pam4_dfe_hint = AutoHint(
        window.btn_pam4_auto_dfe, MARKED_DFE,
        lambda: tuple(window.pam4_dfe_taps_current),
        lambda: tuple(auto_pam4_dfe_taps(window.pam4_config())),
        lambda better: _more_taps_advice(window, better),
    )
    window.auto_hints = (window.phase_hint, window.dfe_hint, window.pam4_dfe_hint)
    # The buttons are hidden while another stage is selected.
    receiver = window.phase_hint, window.dfe_hint
    for hint in receiver:
        hint.marked.connect(
            lambda: window.signal_chain.set_marked("dfe", any(hint.is_marked() for hint in receiver))
        )
