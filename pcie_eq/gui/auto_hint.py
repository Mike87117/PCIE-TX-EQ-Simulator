"""Marks an Auto button when it should be pressed."""

from dataclasses import replace

from PyQt5.QtCore import QObject, QTimer

from pcie_eq.auto_tune import auto_dfe_taps, auto_pam4_dfe_taps, auto_sampling_phase
from pcie_eq.gui.constants import SPB
from pcie_eq.gui.help_language import english_tip, set_tip
from pcie_eq.gui.value_edit import no_negative_zero
from pcie_eq.pipeline import run_simulation

__all__ = ["AutoHint", "build_auto_hints"]

# Wait for a pause, so that dragging a slider stays smooth.
_DELAY_MS = 200
_MARKED_STYLE = "background-color: #ffd54f; color: black;"


class AutoHint(QObject):
    """
    Remembers what an Auto button chose, and marks the button when it would now choose something else.

    current() returns the values in use and tune() the values that Auto would choose, both as
    tuples. Values that the user has chosen by hand are marked only if advise(better) returns a
    reason for it. Without advise they are never marked.
    """

    def __init__(self, button, marked_text, current, tune, advise=None):
        super().__init__(button)
        self._button = button
        self._text, self._tip = button.text(), english_tip(button)
        self._marked_text = marked_text
        self._current, self._tune, self._advise = current, tune, advise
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
        if self._advise is not None or self.is_auto_result():
            self._timer.start()
        else:
            self._timer.stop()
            self._mark(None)

    def check(self):
        better = self._tune()
        if better == self._current():
            self._mark(None)
        elif self.is_auto_result():
            now, then = (no_negative_zero(" / ".join(f"{x:.3f}" for x in values)) for values in (better, self.tuned))
            self._mark(
                f"Other settings have changed since the last Auto. It would now choose\n{now} instead of {then}.\n"
                "Click to update."
            )
        else:
            self._mark(self._advise(better) if self._advise is not None else None)

    def is_marked(self):
        return self._button.text() == self._marked_text

    def is_auto_result(self):
        return self.tuned is not None and self._current() == self.tuned

    def _mark(self, reason):
        if reason is None:
            if self.is_marked():
                self._button.setText(self._text)
                set_tip(self._button, self._tip)
                self._button.setStyleSheet("")
            return
        self._button.setText(self._marked_text)
        set_tip(self._button, reason)
        self._button.setStyleSheet(_MARKED_STYLE)


def _phase_advice(window, better):
    """Point out a phase that hides an eye: it shows less than half of the height that Auto would find."""
    config = replace(window.nrz_config(), noise_rms=0.0)
    is_dfe = window.nrz_rx_stage() == "DFE"

    def eye(phase):
        tuned = replace(config, sampling_phase=phase)
        if not is_dfe:
            return run_simulation(tuned).ctle_eye_metrics["eye_height"]
        # Only the phase is judged here, so both phases get their best taps.
        return run_simulation(replace(tuned, dfe_taps=auto_dfe_taps(tuned))).dfe_eye_metrics["eye_height"]

    height, best = eye(config.sampling_phase), eye(round(better[0] * SPB))
    if best <= 0.0 or height >= best / 2:
        return None
    return (
        f"The eye height at this phase is only {height:.2f}. Auto would use the phase {better[0]:.3f}, "
        f"where it is {best:.2f}.\nBoth are measured after "
        + ("a DFE with Auto taps" if is_dfe else "CTLE") + " and without noise and crosstalk. Click to use it."
    )


def _more_taps_advice(window, better):
    """The PAM4 taps without a slider are never chosen by hand, so they should always fit."""
    if tuple(window.pam4_dfe_taps_current[3:]) == better[3:]:
        return None
    return (
        "Other settings have changed, and DFE taps 4 to 16 do not fit any more.\n"
        "Click to set all taps, including the first three."
    )


def build_auto_hints(window):
    window.phase_hint = AutoHint(
        window.btn_auto_phase, "Auto !",
        lambda: (window.sampling_phase_current / SPB,),
        lambda: (auto_sampling_phase(window.nrz_config(), window.nrz_rx_stage()) / SPB,),
        lambda better: _phase_advice(window, better),
    )
    window.dfe_hint = AutoHint(
        window.btn_auto_dfe, "Auto DFE (outdated)",
        lambda: (window.dfe_tap1_current, window.dfe_tap2_current, window.dfe_tap3_current),
        lambda: tuple(auto_dfe_taps(window.nrz_config())),
    )
    window.pam4_dfe_hint = AutoHint(
        window.btn_pam4_auto_dfe, "Auto DFE (outdated)",
        lambda: tuple(window.pam4_dfe_taps_current),
        lambda: tuple(auto_pam4_dfe_taps(window.pam4_config())),
        lambda better: _more_taps_advice(window, better),
    )
    window.auto_hints = (window.phase_hint, window.dfe_hint, window.pam4_dfe_hint)
