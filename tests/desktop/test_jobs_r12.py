"""Cooperative cancel, publication boundary and real Qt worker failure/retry."""
from qt_worker_wait import worker_tick
import threading

import pytest
from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop.jobs import JobCancelled, JobControl
from desktop.app import StudioWindow
from backend.studio.service import Studio


def test_cancel_before_publication_leaves_previous_data(tmp_path):
    with Studio(tmp_path / "work") as studio:
        source = tmp_path / "source.png"
        Image.new("RGB", (10, 10)).save(source)
        token = JobControl()
        assert token.cancel()
        with pytest.raises(JobCancelled):
            studio.import_file(source, before_commit=token.publish)
        assert len(studio.list_assets()) == 1
        destination = tmp_path / "result.zip"
        destination.write_bytes(b"previous")
        # Existing file rejection now precedes publication/cancellation.
        with pytest.raises(ValueError,match="уже существует"):
            studio.write_export(destination, b"new", before_commit=token.publish)
        assert destination.read_bytes() == b"previous"
        fresh=tmp_path/"fresh.zip"
        with pytest.raises(JobCancelled):
            studio.write_export(fresh,b"new",before_commit=token.publish)
        assert not fresh.exists()
        assert not list(tmp_path.glob(".mlf-export-*"))
        token = JobControl()
        token.publish()
        assert not token.cancel()
        token.checkpoint()


def test_worker_failure_and_retry_keep_gui_alive(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(str(args[-1])))
    window = StudioWindow(Studio(tmp_path / "work"))
    window.show()
    entered, release = threading.Event(), threading.Event()
    completed = []

    def fail(control):
        entered.set()
        if not release.wait(5):
            raise RuntimeError("test timeout")
        raise ValueError("injected failure")

    def wait():
        for _ in range(1000):
            if window._job is None:
                return
            worker_tick(10)
        pytest.fail("worker timeout")

    try:
        window.start_job("test", fail, completed.append)
        assert entered.wait(2)
        assert not window.splitter.isEnabled()
        assert not window.editor_toolbar.isEnabled()
        assert not window.zoom_in_btn.isEnabled()
        window.close()
        assert window.isVisible()
        release.set()
        wait()
        assert errors == ["injected failure"]
        assert window.splitter.isEnabled()
        assert window.editor_toolbar.isEnabled() and window.zoom_in_btn.isEnabled()
        window.start_job("retry", lambda control: 42, completed.append)
        wait()
        assert completed == [42]
    finally:
        release.set()
        if window._job:
            window._job.wait(5000)
            app.processEvents()
        window.close()



@pytest.mark.parametrize("stage", ["constructor", "start"])
def test_worker_startup_failure_recovers_gui_and_allows_retry(tmp_path, monkeypatch, stage):
    from desktop import app as editor_module
    from PySide6.QtCore import Qt

    app = QApplication.instance() or QApplication([])
    window = StudioWindow(Studio(tmp_path / "work"))
    errors, completed = [], []
    monkeypatch.setattr(window, "show_error", lambda error: errors.append(str(error)))
    window.show()
    original = window.asset.copy()

    def fail(*args, **kwargs):
        raise RuntimeError("injected startup failure")

    def unexpected(control):
        pytest.fail("Failed startup must not execute operation")

    try:
        with monkeypatch.context() as patch:
            if stage == "constructor":
                patch.setattr(editor_module, "StudioJob", fail)
            else:
                patch.setattr(editor_module.StudioJob, "start", fail)
            window.start_job("startup failure", unexpected, completed.append)
        assert window._job is None and window._job_done is None
        assert window.splitter.isEnabled() and window.acceptDrops()
        assert window.editor_toolbar.isEnabled()
        assert not window.job_progress.isVisible() and not window.job_cancel.isVisible()
        assert errors == ["injected startup failure"] and not completed
        QTest.mouseClick(window.zoom_in_btn, Qt.MouseButton.LeftButton)
        assert window.canvas.zoom > 1
        assert window.asset == original and not window.dirty
        window.start_job("retry", lambda control: 42, completed.append)
        for _ in range(1000):
            if window._job is None:
                break
            worker_tick(10)
        assert window._job is None and completed == [42]
        assert window.splitter.isEnabled() and window.acceptDrops()
        assert window.editor_toolbar.isEnabled()
    finally:
        if window._job:
            window._job.wait(5000)
            app.processEvents()
        window.close()


def test_worker_cancel_button_restores_controls(tmp_path, monkeypatch):
    from PySide6.QtCore import Qt

    app = QApplication.instance() or QApplication([])
    window = StudioWindow(Studio(tmp_path / "work"))
    errors, completed = [], []
    monkeypatch.setattr(window, "show_error", lambda error: errors.append(str(error)))
    entered, release = threading.Event(), threading.Event()
    window.show()

    def operation(control):
        entered.set()
        if not release.wait(5):
            raise RuntimeError("test timeout")
        control.checkpoint()
        return 42

    try:
        window.start_job("cancel test", operation, completed.append)
        assert entered.wait(2)
        assert window.job_cancel.isEnabled() and not window.splitter.isEnabled()
        assert not window.editor_toolbar.isEnabled() and not window.zoom_in_btn.isEnabled()
        QTest.mouseClick(window.job_cancel, Qt.MouseButton.LeftButton)
        assert not window.job_cancel.isEnabled()
        release.set()
        for _ in range(1000):
            if window._job is None:
                break
            worker_tick(10)
        assert window._job is None and not completed and not errors
        assert window.splitter.isEnabled() and window.acceptDrops()
        assert window.editor_toolbar.isEnabled()
        assert not window.job_cancel.isVisible() and not window.job_progress.isVisible()
        assert "отменена" in window.status.text()
    finally:
        release.set()
        if window._job:
            window._job.wait(5000)
            app.processEvents()
        window.close()


def test_worker_polling_does_not_starve_python_thread(tmp_path, monkeypatch):
    """Real Qt job must progress while the GUI waits, including queued completion."""
    import time

    app = QApplication.instance() or QApplication([])
    window = StudioWindow(Studio(tmp_path / "work"))
    errors, completed = [], []
    monkeypatch.setattr(window, "show_error", lambda error: errors.append(str(error)))
    window.show()

    def operation(control):
        # Exercise repeated GIL release/reacquisition, not the runner's
        # minimum nonzero sleep granularity. A zero-duration sleep releases
        # the GIL without demanding 1000 individually timed OS wakeups.
        # Same real worker, checkpoints, queued result and six-second guard.
        for _ in range(1000):
            control.checkpoint()
            time.sleep(0)
        return 1000

    try:
        window.start_job("worker polling regression", operation, completed.append)
        deadline = time.monotonic() + 6
        while window._job is not None and time.monotonic() < deadline:
            worker_tick(10)
        assert window._job is None, "Worker starved while processing GUI events"
        assert completed == [1000] and not errors
        assert window.splitter.isEnabled() and window.editor_toolbar.isEnabled()
    finally:
        if window._job is not None:
            window._job.control.cancel()
            window._job.wait(5000)
            app.processEvents()
        window.close()
