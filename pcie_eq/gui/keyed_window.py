"""Window for a calculation of some seconds, which is repeated only when its result would change."""

from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtWidgets import QProgressBar

from pcie_eq.gui.background_job import BackgroundJob, Stopped
from pcie_eq.gui.statistical_window import FollowingWindow

__all__ = ["KeyedWindow"]

# These calculations must not keep the quick statistical windows waiting, or touch any Qt object.
_WORKERS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="keyed-window")


class KeyedWindow(FollowingWindow):
    """
    A subclass takes inputs with a key, which is equal for all settings with the same result.

    It calls _make_progress() in _build(). _calculate(inputs, report) calls report(done, total) between its
    steps. A change of the key stops the running calculation, and so does closing the window. A change that
    leaves the key as it is only calls _draw().
    """

    def __init__(self, main_window, title):
        super().__init__(main_window, title)
        self._background = None

    def _make_progress(self):
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        # The row must not move when the calculation ends.
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(policy)
        return self.progress

    def has_result_for(self, inputs):
        return self.result is not None and self.inputs.key == inputs.key

    def schedule_update(self):
        if not self.isVisible():
            return
        inputs = self._take_inputs()
        is_waiting = self._timer.isActive() or self._is_outdated
        if self._job is not None and not is_waiting and self._job_inputs.key == inputs.key:
            return  # This is already being calculated.
        if self._job is None and not is_waiting and self.has_result_for(inputs):
            self._draw()
            return
        super().schedule_update()

    def update_now(self):
        if self._job is None:
            inputs = self._take_inputs()
            if self.has_result_for(inputs):
                self._timer.stop()
                self._draw()
                self._set_status("")
                return
        else:
            self._background.is_stopped = True
        super().update_now()

    def _start(self, inputs):
        self._background = BackgroundJob(_WORKERS, self._calculate, inputs)
        return self._background.future

    def _check_job(self):
        self.progress.setRange(0, self._background.total)
        self.progress.setValue(self._background.done)
        if self._job.done() and not self._is_outdated and isinstance(self._job.exception(), Stopped):
            # The window was closed. The result from before still belongs to its inputs.
            self._poll.stop()
            self._job = None
            self._set_status("")
            return
        super()._check_job()

    def _set_status(self, text):
        super()._set_status(text)
        self.progress.setVisible(self.is_busy())

    def hideEvent(self, event):
        if not event.spontaneous():  # Not when the window is only minimized.
            self._timer.stop()  # A change that still waits is calculated when the window opens again.
            if self._job is not None:
                self._background.is_stopped = True
        super().hideEvent(event)
