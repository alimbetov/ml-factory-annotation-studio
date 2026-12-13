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
