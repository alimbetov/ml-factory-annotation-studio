"""Keep one QApplication alive in GUI suites without importing Qt in CPU-only suites."""
import os
import sys
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

import pytest

@pytest.fixture(scope="session",autouse=True)
def desktop_qapplication_lifetime():
    # Test collection has imported QtWidgets in native GUI suites. Classical CPU
    # tests deliberately do not need Qt or the system EGL libraries.
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = (widgets.QApplication.instance() or widgets.QApplication([])) if widgets else None
    yield app
    if app is not None:
        app.processEvents()


@pytest.fixture
def close_test_editor():
    """Explicit discard at teardown of a disposable test-owned editor."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    def close(window):
        assert window._job is None, "Editor teardown with active worker"
        window.canvas.cancel_pending()
        assert not window.canvas.pointer_capture_active()

        def discard(parent, title, message, *args, **kwargs):
            assert parent is window and title == "Несохранённая разметка", (
                "Unexpected teardown question", title, message)
            return QMessageBox.StandardButton.Yes

        with pytest.MonkeyPatch.context() as cleanup:
            # Keep the actual close guard even when a test stubbed it.
            cleanup.setattr(window, "confirm_discard",
                            type(window).confirm_discard.__get__(window))
            cleanup.setattr(QMessageBox, "question", discard)
            assert window.close(), "Editor close rejected during teardown"
        window.deleteLater()
        QApplication.processEvents()

    return close
