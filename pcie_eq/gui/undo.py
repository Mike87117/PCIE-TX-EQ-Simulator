"""Undo and redo for the settings of both tabs."""

import numpy as np
from PyQt5.QtCore import QElapsedTimer
from PyQt5.QtWidgets import QAbstractButton, QSlider

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.value_edit import ValueEdit

__all__ = ["UndoHistory", "build_edit_menu"]

MAX_STEPS = 100
# Quick changes of the same setting, for example with the arrow keys, are one step.
MERGE_MS = 1000

_NRZ = (
    "current_preset", "control_mode", "cm1_current", "cp1_current", "pre_db_current", "de_db_current",
    "channel_alpha_current", "noise_rms_current", "jitter_rms_current", "jitter_dj_current", "jitter_dcd_current",
    "random_bits",
    "sampling_phase_current", "ctle_boost_current", "dfe_tap1_current", "dfe_tap2_current", "dfe_tap3_current",
)
_PAM4 = (
    "gen6_preset_current", "pam4_cm2_current", "pam4_cm1_current", "pam4_cp1_current", "pam4_alpha_current",
    "pam4_noise_rms_current", "pam4_jitter_rms_current", "pam4_jitter_dj_current", "pam4_jitter_dcd_current",
    "pam4_ctle_boost_current", "pam4_symbols",
)
# These change only what is shown. They are restored with a step, but are not a step themselves.
_VIEW = ("rx_view_mode", "pam4_rx_view_mode", "pam4_eye_mode", "auto_results")
# Both tabs use these.
_SHARED = {"tx_swing", "eye_limits"}
_PLAIN = (str, int, float, np.number)
_NRZ_KEYS = {*_NRZ, "pattern", "channel", "crosstalk", "ctle"}
_VIEW_KEYS = {False: {"rx_view_mode"}, True: {"pam4_rx_view_mode", "pam4_eye_mode"}}


def _capture(window):
    """
    Return the settings by name. Arrays and loaded files are not copied, because the program
    replaces them and never changes them. A step is therefore small even with a large file.
    """
    state = {name: getattr(window, name) for name in (*_NRZ, *_PAM4, *_VIEW[:3])}
    state["pattern"] = window.pattern_combo.currentText()
    state["channel"] = window.channel_menu.state()
    state["pam4_channel"] = window.pam4_channel_menu.state()
    state["crosstalk"] = window.crosstalk_menu.state()
    state["pam4_crosstalk"] = window.pam4_crosstalk_menu.state()
    state["ctle"] = window.ctle_menu.state()
    state["pam4_ctle"] = window.pam4_ctle_menu.state()
    state["pam4_dfe_taps"] = tuple(window.pam4_dfe_taps_current)
    state["tx_swing"] = window.units.swing_mv
    state["eye_limits"] = tuple(window.units.limits.items())
    state["auto_results"] = tuple(hint.tuned for hint in window.auto_hints)
    return state


def _same(first, second):
    if first is second:
        return True
    if isinstance(first, tuple) and isinstance(second, tuple):
        return len(first) == len(second) and all(map(_same, first, second))
    # Loaded files and random patterns count as equal only if they are the same object.
    return isinstance(first, _PLAIN) and isinstance(second, _PLAIN) and first == second


def _differences(first, second):
    return {name for name in first if not _same(first[name], second[name])}


class UndoHistory:
    """Records a step after each change of a setting. record() is called after every redraw."""

    def __init__(self, window):
        self._window = window
        self._current = self._saved = None
        self._undo, self._redo = [], []
        self._last_names = set()
        self._timer = QElapsedTimer()
        self._is_restoring = False

    def start(self):
        """Begin with the current settings. Until then record() does nothing."""
        self._sliders = self._window.findChildren(QSlider)
        # Pressing any control starts a new step, even right after another change.
        for slider in self._sliders:
            slider.sliderPressed.connect(self.begin_step)
        for button in self._window.findChildren(QAbstractButton):
            button.pressed.connect(self.begin_step)
        self._current = _capture(self._window)
        self.mark_saved()
        self._update_actions()

    def mark_saved(self):
        """The current settings are now in a file, or are those of a new window."""
        self._saved = self._current

    def has_unsaved_changes(self):
        """What is only shown does not count, as for the steps."""
        return bool(_differences(self._saved, self._current) - set(_VIEW))

    def begin_step(self):
        """The next change is a step of its own, even right after another change of the same settings."""
        self._last_names.clear()

    def record(self):
        if self._current is None or self._is_restoring:
            return
        state = _capture(self._window)
        names = _differences(self._current, state) - set(_VIEW)
        if names:
            same_action = self._last_names and (
                self._is_slider_down() or (names <= self._last_names and self._timer.elapsed() < MERGE_MS)
            )
            if not same_action:
                self._undo.append(self._current)
                del self._undo[:-MAX_STEPS]
                self._last_names.clear()
            self._last_names |= names
            self._timer.start()
            self._redo.clear()
        self._current = state
        self._update_actions()

    def current_state(self):
        """The settings after the last redraw, for restore_tab()."""
        return self._current

    def restore_tab(self, state, is_pam4):
        """
        Go back to an earlier state of one tab. This is a new step, so it can be undone.

        The transmitter swing belongs to the state. The eye limits do not, because they are no setting of the link.
        """
        if self._is_slider_down():
            return
        self._window.finish_editing()
        own = {name for name in state if (name not in _NRZ_KEYS) == is_pam4 and name not in _VIEW}
        own = own - _SHARED | _VIEW_KEYS[is_pam4] | {"tx_swing"}
        merged = {name: state[name] if name in own else value for name, value in self._current.items()}
        merged["auto_results"] = tuple(
            old if (hint is self._window.pam4_dfe_hint) == is_pam4 else new
            for hint, old, new in zip(self._window.auto_hints, state["auto_results"], self._current["auto_results"])
        )
        self._last_names.clear()
        self._restore(merged)

    def undo(self):
        self._go(self._undo, self._redo)

    def redo(self):
        self._go(self._redo, self._undo)

    def _go(self, source, target):
        if self._is_slider_down():
            return
        focused = self._window.focusWidget()
        if isinstance(focused, ValueEdit) and focused.is_being_typed():
            focused.clearFocus()  # Uses the typed value, which then is the step to undo.
        if not source:
            return
        state = source.pop()
        target.append(self._current)
        names = _differences(self._current, state) - set(_VIEW)
        self._current = state
        self._last_names.clear()
        self._is_restoring = True
        try:
            self._restore(state)
        finally:
            self._is_restoring = False
        # Show the tab where something changed.
        names -= _SHARED
        if names and names <= _NRZ_KEYS:
            self._window.tabs.setCurrentWidget(self._window.nrz_tab)
        elif names and not names & _NRZ_KEYS:
            self._window.tabs.setCurrentWidget(self._window.pam4_tab)
        self._update_actions()

    def _restore(self, state):
        window = self._window
        with window.ui_sync() as active:
            if not active:
                return
            for name in (*_NRZ, *_PAM4, *_VIEW[:3]):
                setattr(window, name, state[name])
            window.pam4_dfe_taps_current = list(state["pam4_dfe_taps"])
            window.select_nrz_pattern(state["pattern"])
            window.channel_menu.restore_state(state["channel"])
            window.pam4_channel_menu.restore_state(state["pam4_channel"])
            window.crosstalk_menu.restore_state(state["crosstalk"])
            window.pam4_crosstalk_menu.restore_state(state["pam4_crosstalk"])
            window.units.swing_mv = state["tx_swing"]
            window.units.limits = dict(state["eye_limits"])
            window.ctle_menu.restore_state(state["ctle"])
            window.pam4_ctle_menu.restore_state(state["pam4_ctle"])
            for hint, tuned in zip(window.auto_hints, state["auto_results"]):
                hint.tuned = tuned
        window.units.redraw()

    def _is_slider_down(self):
        return any(slider.isSliderDown() for slider in self._sliders)

    def _update_actions(self):
        self._window.action_undo.setEnabled(bool(self._undo))
        self._window.action_redo.setEnabled(bool(self._redo))


def build_edit_menu(window):
    menu = window.menuBar().addMenu("&Edit")
    menu.setToolTipsVisible(True)
    window.action_undo = menu.addAction("&Undo", window.undo_history.undo, "Ctrl+Z")
    window.action_redo = menu.addAction("&Redo", window.undo_history.redo, "Ctrl+Y")
    set_tip(window.action_undo, "Take back the last change of a setting, in either tab.")
    set_tip(window.action_redo, "Repeat the change that was taken back last.")
    # Settings can be applied from these windows, so the keys must work there too.
    for other in (window.nrz_preset_table, window.pam4_preset_table, window.nrz_eq_search, window.pam4_eq_search,
                  window.nrz_compare, window.pam4_compare, window.nrz_sweep, window.pam4_sweep,
                  window.nrz_tap_map, window.pam4_tap_map, window.pam4_error_bursts, window.nrz_rates, window.pam4_rates,
                  window.nrz_tdr, window.pam4_tdr, window.nrz_jitter, window.pam4_jitter,
                  window.nrz_parts, window.pam4_parts, window.units_window):
        other.addActions([window.action_undo, window.action_redo])
