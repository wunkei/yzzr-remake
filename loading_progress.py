"""Cooperative, main-thread progress for completed local loading work."""
from contextvars import ContextVar
from dataclasses import dataclass
import time


_checkpoint = ContextVar("loading_checkpoint", default=None)


def loading_checkpoint(completed=None, total=None):
    """Keep the window responsive inside a loader; optionally report its work."""
    callback = _checkpoint.get()
    if callback is not None:
        callback(completed, total)


@dataclass(frozen=True)
class LoadingStatus:
    completed: int
    total: int
    fraction: float = 0.0

    @property
    def percent(self):
        if self.completed == self.total:
            return 100
        return min(99, int(100 * (self.completed + self.fraction) / self.total))


class LoadingProgress:
    def __init__(self, total, render, pump_events, *, now=time.perf_counter):
        if total < 1:
            raise ValueError("Loading must contain at least one task")
        self.total = total
        self.completed = 0
        self.fraction = 0.0
        self.render = render
        self.pump_events = pump_events
        self.now = now
        self.started = now()
        self.last_draw = float("-inf")
        self.publish(force=True)

    @property
    def status(self):
        return LoadingStatus(self.completed, self.total, self.fraction)

    def publish(self, *, force=False):
        self.pump_events()
        current = self.now()
        if force or current - self.last_draw >= 1 / 27:
            self.render(self.status, current - self.started)
            self.last_draw = current

    def checkpoint(self, completed=None, total=None):
        if completed is not None and total:
            # A task is complete only after it returns successfully.
            self.fraction = max(self.fraction, min(0.99, max(0, completed / total)))
        self.publish()

    def run(self, function, *args, **kwargs):
        if self.completed >= self.total:
            raise RuntimeError("More loading tasks than declared")
        self.publish()
        token = _checkpoint.set(self.checkpoint)
        try:
            result = function(*args, **kwargs)
        finally:
            _checkpoint.reset(token)
        self.completed += 1
        self.fraction = 0.0
        self.publish(force=self.completed == self.total)
        return result
