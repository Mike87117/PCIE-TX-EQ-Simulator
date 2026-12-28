"""The steps of undo and redo, without an interface. The desktop program and the web page use them."""

import time

import numpy as np

__all__ = ["MAX_STEPS", "MERGE_S", "Steps", "differences"]

MAX_STEPS = 100
# Quick changes of the same setting, for example with the arrow keys, are one step.
MERGE_S = 1.0
_PLAIN = (str, int, float, np.number)


def _same(first, second):
    if first is second:
        return True
    if isinstance(first, tuple) and isinstance(second, tuple):
        return len(first) == len(second) and all(map(_same, first, second))
    # Loaded files and random patterns count as equal only if they are the same object.
    return isinstance(first, _PLAIN) and isinstance(second, _PLAIN) and first == second


def differences(first, second):
    """Return the names of the settings that differ in two states, which are dicts with the same names."""
    return {name for name in first if not _same(first[name], second[name])}


class Steps:
    """
    States of the settings before each step.

    A state is not copied, so nothing in it may be changed later. A step is therefore small even with a large file.
    """

    def __init__(self):
        self._current = None
        self._undo, self._redo = [], []
        self._last_names, self._time = set(), 0.0

    def begin_step(self):
        """The next change is a step of its own, even right after another change of the same settings."""
        self._last_names.clear()

    def add(self, state, names, is_held=False):
        """
        Take the state after a change of the named settings. While a slider is held, all changes are one step.

        Return whether a new step has begun.
        """
        is_new = False
        if names:
            now = time.monotonic()
            is_same_action = self._last_names and (
                is_held or (names <= self._last_names and now - self._time < MERGE_S)
            )
            if not is_same_action:
                self._undo.append(self._current)
                del self._undo[:-MAX_STEPS]
                self._last_names.clear()
                is_new = True
            self._last_names |= names
            self._time = now
            self._redo.clear()
        self._current = state
        return is_new

    def take(self, is_redo):
        """Go one step back or forward. Return the new state, or None if there is none."""
        source, target = (self._redo, self._undo) if is_redo else (self._undo, self._redo)
        if not source:
            return None
        target.append(self._current)
        self._current = source.pop()
        self._last_names.clear()
        return self._current

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)
