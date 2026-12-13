"""R1A native shell tests; run with QT_QPA_PLATFORM=offscreen."""
import time

from PySide6.QtWidgets import QApplication, QPushButton

from backend.studio.service import Studio
from desktop.client_shell import ClientWindow, DemoEntry, mock_receipts


def test_mock_entry_has_no_live_login():
    app = QApplication.instance() or QApplication([])
    dialog = DemoEntry()
    buttons = dialog.findChildren(QPushButton)
    assert not next(b for b in buttons if b.text().startswith("LIVE")).isEnabled()
    assert dialog.enter.isEnabled()
    dialog.close()


def test_shell_catalog_receipt_and_editor(tmp_path):
    app = QApplication.instance() or QApplication([])
    with Studio(tmp_path / "shell") as studio:
        window = ClientWindow(studio)
        try:
            assert window.pages.currentWidget() is window.incoming
            assert window.catalog.count() == 1
            assert len(window.fixture_sha) == 64
            window.open_page(window.outgoing)
            assert not window.send_action.isEnabled()
            assert window.outgoing_items.count() == 0
            before = len(studio.list_assets())
            window.open_page(window.incoming)
            window.import_fixture()
            deadline = time.monotonic() + 20
            while window._job is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.01)
            assert window._job is None
            assert len(studio.list_assets()) == before + 1
            assert window.pages.currentWidget() is window.editor_page
            asset = window.asset
            assert asset["name"] == "demo-server.png"
            saved = studio.save(asset["id"], asset["revision"], [
                {"id": "obj-test", "categoryId": "class-1",
                 "points": [[10, 10], [40, 10], [40, 40], [10, 40]]}
            ])
            studio.approve_mock(asset["id"], saved["revision"])
            window.load_asset(asset["id"])
            window.open_page(window.outgoing)
            assert window.outgoing_items.count() == 1
            assert window.send_action.isEnabled()
            receipt = studio.mock_submit()
            assert receipt["status"] == "MOCK_ACCEPTED"
            assert studio.mock_submit()["receiptId"] == receipt["receiptId"]
            window.open_page(window.history)
            assert window.receipt_list.count() == 1
            assert receipt["receiptId"] in window.receipt_list.item(0).text()
        finally:
            if window._job is not None:
                window._job.wait()
                app.processEvents()
            window.close()
    with Studio(tmp_path / "shell") as studio:
        assert mock_receipts(studio)[0]["receiptId"] == receipt["receiptId"]
