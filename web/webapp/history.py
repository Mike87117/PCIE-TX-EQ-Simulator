"""Undo and redo for the settings of both tabs, the transmitter swing and the eye limits."""

from collections import namedtuple

from pcie_eq.undo_steps import Steps, differences

__all__ = ["History"]

# These are restored with a step, but are no step themselves.
_VIEW = {"view", "eye_mode", "auto_taps", "auto_phase"}
# These follow from other settings.
_DERIVED = {"message", "_s21_channel", "_s21_details", "_custom_details", "mode"}
_SHARED = "shared"

# compared has every setting by (tab, name), and the others go back to them.
_State = namedtuple("_State", "compared tabs swing_mv limits")


class History(Steps):
    def __init__(self, tabs, units):
        super().__init__()
        self._tabs, self._units, self._drag = tabs, units, None
        self._current = self._take()
        self.mark_saved()

    def _take(self):
        states = {key: tab.state() for key, tab in self._tabs.items()}
        compared = {
            (_SHARED, "swing"): self._units.swing_mv, (_SHARED, "limits"): tuple(self._units.limits.items()),
        }
        for key, (values, channel, bits) in states.items():
            # The symbols of an NRZ pattern follow from its name and the random bits.
            sent = bits["random"] if "random" in bits else bits["symbols"]
            compared |= {(key, name): value for name, value in values.items()} | {(key, "sent"): sent}
            # Both the channel and the crosstalk have a strength.
            compared |= {(key, "channel", name): value for name, value in vars(channel).items()}
        return _State(compared, states, self._units.swing_mv, self._units.limits)

    @staticmethod
    def _changes(first, second):
        return {name for name in differences(first.compared, second.compared) if name[-1] not in _VIEW | _DERIVED}

    def record(self, drag=None, is_new=False):
        """
        Call this after every change.

        drag is a number for each time a slider is held, and is_new is set for a change that is a step of its own.
        """
        if is_new or (drag and drag != self._drag):
            self.begin_step()
        self._drag = drag
        state = self._take()
        self.add(state, self._changes(self._current, state), is_held=bool(drag))

    def go(self, is_redo):
        """Go one step back or forward. Return the key of the tab in which something has changed, or None."""
        before, state = self._current, self.take(is_redo)
        if state is None:
            return None
        for key, saved in state.tabs.items():
            self._tabs[key].restore(saved)
        self._units.swing_mv, self._units.limits = state.swing_mv, state.limits
        changed = {name[0] for name in self._changes(before, state)} - {_SHARED}
        return changed.pop() if len(changed) == 1 else None

    def mark_saved(self):
        """The settings are now in a file, or are those of a new page."""
        self._saved = self._current

    def describe(self):
        return {
            "can_undo": self.can_undo, "can_redo": self.can_redo, "is_changed": bool(self._changes(self._saved, self._current)),
        }
