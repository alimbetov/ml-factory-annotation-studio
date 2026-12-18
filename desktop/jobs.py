"""Single Qt worker with cooperative cancellation and explicit publication boundary."""
from __future__ import annotations

from threading import Lock, get_ident
from time import monotonic
from uuid import uuid4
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

    def __init__(self, operation, parent=None, *, journal=None, label="Desktop job"):
        super().__init__(parent)
        self.operation = operation
        self.journal = journal
        self.label = label
        self.identifier = str(uuid4())
        self.control = JobControl(self.progress.emit)
        self.control.job_id=self.identifier
        self.result = None
        self.error = None
        self.cancelled = False
        self.phase = "CREATED"
        self.phase_started = monotonic()
        self.worker_thread_id = None

    def _phase(self, name):
        self.phase = name
        self.phase_started = monotonic()

    def run(self):
        self.worker_thread_id = get_ident()
        self._phase("JOURNAL_START")
        recorded = False
        state = "FAILED"
        try:
            if self.journal is not None:
                self.journal.start_job_record(self.identifier, self.label)
                recorded = True
            self._phase("OPERATION")
            self.control.checkpoint()
            self.result = self.operation(self.control)
            self._phase("OPERATION_DONE")
            state = "SUCCEEDED"
        except JobCancelled as exc:
            self.cancelled = True
            self.error = str(exc)
            state = "CANCELLED"
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            # After crossing publication boundary an exception may have occurred
            # after commit. Never label such a result as definitively rolled back.
            if self.control._committing:
                state = "INTERRUPTED_UNVERIFIED"
        finally:
            self._phase("JOURNAL_FINISH")
            if recorded:
                try:
                    self.journal.finish_job_record(self.identifier, state)
                except Exception:
                    self.cancelled = False
                    self.error = "Статус задания не сохранён. Проверьте workspace перед повтором."

