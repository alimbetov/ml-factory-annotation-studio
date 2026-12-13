"""One native Qt application per desktop test process; preserve its lifetime."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

import pytest
from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="session",autouse=True)
def desktop_qapplication_lifetime():
    app = QApplication.instance() or QApplication([])
    yield app
    app.processEvents()
