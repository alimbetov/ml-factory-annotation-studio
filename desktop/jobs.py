"""Single Qt worker with cooperative cancellation and explicit publication boundary."""
from __future__ import annotations

from threading import Lock
from PySide6.QtCore import QThread, Signal


class JobCancelled(Exception):
    pass


class JobControl:
    def __init__(self, progress=lambda message: None):
        self._lock = Lock()
        self._cancelled = False
        self._committing = False
        self.progress = progress

    def cancel(self):
        with self._lock:
            if self._committing:
                return False
            self._cancelled = True
            return True

    def checkpoint(self):
        with self._lock:
            if self._cancelled:
                raise JobCancelled("Операция отменена до публикации")

    def publish(self):
        with self._lock:
            if self._cancelled:
                raise JobCancelled("Операция отменена до публикации")
            self._committing = True
        self.progress("Публикация результата…")


class StudioJob(QThread):
    progress = Signal(str)

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.control = JobControl(self.progress.emit)
        self.result = None
        self.error = None
        self.cancelled = False

    def run(self):
        try:
            self.control.checkpoint()
            self.result = self.operation(self.control)
        except JobCancelled as exc:
            self.cancelled = True
            self.error = str(exc)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
