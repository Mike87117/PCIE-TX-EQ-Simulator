"""Undo and redo for the settings of both tabs."""

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QAbstractButton, QSlider

from pcie_eq.gui.help_language import set_tip
from pcie_eq.gui.value_edit import ValueEdit
from pcie_eq.help_texts import EDIT_TIPS
from pcie_eq.undo_steps import Steps, differences

__all__ = ["UndoHistory", "build_edit_menu"]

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
_VIEW = ("rx_view_mode", "pam4_rx_view_mode", "pam4_eye_mode", "auto_results", "lessons")
# Both tabs use these.
_SHARED = {"tx_swing", "eye_limits"}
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
    state["lessons"] = window.lesson_states()
    return state


class UndoHistory(Steps):
    """Records a step after each change of a setting. record() is called after every redraw."""

    def __init__(self, window):
        super().__init__()
        self._window, self._saved, self._is_restoring = window, None, False
        self._drag, self._is_dragging = 0, False
        self.nrz_steps = self.pam4_steps = 0  # Steps that changed each tab, also those back and forward.

    def start(self):
        """Begin with the current settings. Until then record() does nothing."""
        self._sliders = self._window.findChildren(QSlider)
        # Pressing any control starts a new step, even right after another change.
        for slider in self._sliders:
            slider.sliderPressed.connect(self._begin_drag)
            slider.sliderReleased.connect(self._release)
        for button in self._window.findChildren(QAbstractButton):
            button.pressed.connect(self.begin_step)
        self._current = _capture(self._window)
        self.mark_saved()
        self._update_actions()

    def _begin_drag(self):
        self._drag, self._is_dragging = self._drag + 1, True
        self.begin_step()

    def _release(self):
        """
        End the drag, but only after the redraw that follows now.

        While a slider is held, some redraws are left out. The last one can then change more settings, such as the
        sampling phase that follows the loss, and they belong to the same step.
        """
        drag = self._drag
        QTimer.singleShot(0, lambda: self._end_drag(drag))

    def _end_drag(self, drag):
        if drag == self._drag:
            self._is_dragging = False

    def mark_saved(self):
        """The current settings are now in a file, or are those of a new window."""
        self._saved = self._current

    def forget_steps(self):
        """Begin again with the current settings, as in a new window."""
        self._undo.clear()
        self._redo.clear()
        self._last_names.clear()
        self.mark_saved()
        self._update_actions()

    def has_unsaved_changes(self):
        """What is only shown does not count, as for the steps."""
        return bool(differences(self._saved, self._current) - set(_VIEW))

    def record(self):
        if self._current is None or self._is_restoring:
            return
        state = _capture(self._window)
        names = differences(self._current, state) - set(_VIEW)
        if self.add(state, names, self._is_dragging or self._is_slider_down()):
            self._count(names)
        self._update_actions()

    def _count(self, names):
        self.nrz_steps += bool(names & _NRZ_KEYS)
        self.pam4_steps += bool(names - _NRZ_KEYS - _SHARED)

    def update_lessons(self):
        """A lesson has changed after the last redraw. This is no step."""
        if self._current is not None and not self._is_restoring:
            self._current = {**self._current, "lessons": self._window.lesson_states()}

    def has_changed_tab(self, state, is_pam4):
        """Whether a setting of a tab is not as in an earlier state, or None for an unknown one."""
        if state is None or self._current is None:
            return True
        names = differences(state, self._current) - set(_VIEW) - _SHARED
        return any((name not in _NRZ_KEYS) == is_pam4 for name in names)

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
        self._go(is_redo=False)

    def redo(self):
        self._go(is_redo=True)

    def _go(self, is_redo):
        if self._is_slider_down():
            return
        focused = self._window.focusWidget()
        if isinstance(focused, ValueEdit) and focused.is_being_typed():
            focused.clearFocus()  # Uses the typed value, which then is the step to undo.
        before, state = self._current, self.take(is_redo)
        if state is None:
            return
        names = differences(before, state) - set(_VIEW)
        self._count(names)
        self._is_restoring = True
        try:
            self._restore(state)
        finally:
            self._is_restoring = False
        self.update_lessons()  # The user can have shown or hidden the lesson since then.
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
            window.restore_lessons(state["lessons"])
        window.units.redraw()

    def _is_slider_down(self):
        return any(slider.isSliderDown() for slider in self._sliders)

    def _update_actions(self):
        self._window.action_undo.setEnabled(self.can_undo)
        self._window.action_redo.setEnabled(self.can_redo)


def build_edit_menu(window):
    menu = window.menuBar().addMenu("&Edit")
    menu.setToolTipsVisible(True)
    window.action_undo = menu.addAction("&Undo", window.undo_history.undo, "Ctrl+Z")
    window.action_redo = menu.addAction("&Redo", window.undo_history.redo, "Ctrl+Y")
    set_tip(window.action_undo, EDIT_TIPS["Undo"])
    set_tip(window.action_redo, EDIT_TIPS["Redo"])
    # Settings can be applied from these windows, so the keys must work there too.
    for other in (window.nrz_preset_table, window.pam4_preset_table, window.nrz_eq_search, window.pam4_eq_search,
                  window.nrz_compare, window.pam4_compare, window.nrz_sweep, window.pam4_sweep,
                  window.nrz_tap_map, window.pam4_tap_map, window.pam4_error_bursts, window.nrz_rates, window.pam4_rates,
                  window.nrz_tdr, window.pam4_tdr, window.nrz_jitter, window.pam4_jitter,
                  window.nrz_parts, window.pam4_parts, window.units_window):
        other.addActions([window.action_undo, window.action_redo])
