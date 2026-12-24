"""A calculation in another thread that can report its progress and be stopped."""

__all__ = ["BackgroundJob", "Stopped"]


class Stopped(Exception):
    """Ends the calculation of a stopped job."""


class BackgroundJob:
    """
    Runs function(*arguments, report) in a worker thread. The owner reads the progress with a timer.

    Nothing here belongs to Qt, and the function must not touch any Qt object.
    """

    def __init__(self, worker, function, *arguments):
        self.done, self.total, self.is_stopped = 0, 1, False
        self.future = worker.submit(function, *arguments, self._report)

    def _report(self, done, total):
        if self.is_stopped:
            raise Stopped
        self.done, self.total = done, total
