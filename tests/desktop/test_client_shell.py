"""R1A native shell tests; run with QT_QPA_PLATFORM=offscreen."""
import time
import pytest

from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtCore import Qt, QPoint

from backend.studio.service import Studio
from desktop.client_shell import ClientWindow, DemoEntry, mock_receipts
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for


def test_mock_entry_has_no_live_login():
    app = QApplication.instance() or QApplication([])
    dialog = DemoEntry()
    buttons = dialog.findChildren(QPushButton)
    assert not next(b for b in buttons if b.text().startswith("LIVE")).isEnabled()
    assert dialog.enter.isEnabled()
    assert dialog.project.count() == 2
    dialog.user.setCurrentText("annotator-b")
    assert dialog.project.count() == 1
    dialog.close()


def test_shell_catalog_receipt_and_editor(tmp_path):
    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    workspace = workspace_for(tmp_path, session)
    with Studio(workspace) as studio:
        window = ClientWindow(studio, session, authority)
        try:
            assert window.pages.currentWidget() is window.incoming
            assert [window.inspector_tabs.tabText(i) for i in range(window.inspector_tabs.count())] == ["Объекты","AI","AUG","Сервис"]
            assert not window.inspector_tabs.isAncestorOf(window.save_btn)
            assert not window.inspector_tabs.isAncestorOf(window.approve_btn)
            assert window.catalog.count() == 3
            window.query.setText("secondary")
            assert window.catalog.count() == 1
            window.query.clear()
            assert len(window.selected_source().sha256) == 64
            window.open_page(window.outgoing)
            assert not window.send_action.isEnabled()
            assert window.outgoing_items.count() == 0
            before = len(studio.list_assets())
            window.open_page(window.incoming)
            window.catalog.setCurrentRow(0)
            window.change_lease("claim")
            window.import_fixture()
            deadline = time.monotonic() + 20
            while window._job is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.01)
            assert window._job is None
            assert len(studio.list_assets()) == before + 1
            assert window.pages.currentWidget() is window.transfers_page
            asset = window.asset
            assert asset["name"] == "demo-server.png"
            assert window.transfer_items.count() == 1
            window.open_page(window.workspace_page)
            assert window.workspace_items.count() == before + 1
            window.workspace_query.setText("demo-server.png")
            assert window.workspace_items.count() == 1
            assert not window.workspace_items.item(0).icon().isNull()
            assert window.workspace_items.item(0).data(Qt.ItemDataRole.UserRole) == asset["id"]
            window.workspace_query.clear()
            with pytest.raises(ValueError, match="PROJECT_TAXONOMY_REQUIRED"):
                studio.save(asset["id"], asset["revision"], [
                    {"id": "obj-test", "categoryId": "class-1",
                     "points": [[10, 10], [40, 10], [40, 40], [10, 40]]}
                ])
            from backend.studio.project_taxonomy import fixture_snapshot
            descriptor, raw = fixture_snapshot(session)
            window._accept_taxonomy(descriptor, window.taxonomy_cache.store(descriptor, raw))
            studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, asset["id"], ["PL-LEAF"])
            saved = studio.save(asset["id"], asset["revision"], [
                {"id": "obj-test", "categoryId": "PL-HEALTHY",
                 "points": [[10, 10], [40, 10], [40, 40], [10, 40]]}
            ])
            approved = studio.approve_mock(asset["id"], saved["revision"])
            window.load_asset(asset["id"])
            window.open_page(window.outgoing)
            assert window.outgoing_items.count() == 1
            assert not window.send_action.isEnabled()
            assert not window.export_action.isEnabled()
            with pytest.raises(ValueError, match="PROJECT_WORKFLOW"):
                studio.mock_submit()
            job = window.outbox.stage(asset["id"], approved["revision"])
            receipt = window.outbox.send(job["id"])
            assert receipt["status"] == "MOCK_ACCEPTED"
            assert window.outbox.send(job["id"])["receiptId"] == receipt["receiptId"]
            window.open_page(window.history)
            assert window.receipt_list.count() == 1
            window.receipt_list.setCurrentRow(0)
            assert receipt["receiptId"] in window.history_detail.toPlainText()
            from desktop.client_shell import ReviewDialog
            from PySide6.QtTest import QTest
            reviewer = ReviewDialog(authority)
            try:
                reviewer.queue.setCurrentRow(0)
                assert reviewer.verified is not None
                assert reviewer.review_objects.count() == 1
                assert reviewer.image.objects[0]["categoryId"] == "PL-HEALTHY"
                assert not reviewer.image.mask_preview.isNull()
                before_objects = list(reviewer.image.objects)
                QTest.mouseClick(reviewer.image, Qt.MouseButton.LeftButton, pos=QPoint(100,100))
                assert reviewer.image.objects == before_objects
                assert not reviewer.image.pending
                assert reviewer.buttons[0].isEnabled()
            finally:
                reviewer.close()
        finally:
            if window._job is not None:
                window._job.wait()
                app.processEvents()
            window.close()
    with Studio(workspace) as studio:
        from backend.studio.mock_outbox import MockOutbox
        assert MockOutbox(studio, session, authority).send(job["id"])["receiptId"] == receipt["receiptId"]
        assert studio.is_project_workflow()
        with pytest.raises(ValueError, match="PROJECT_WORKFLOW"):
            studio.export_bytes()


def test_project_palette_reclassifies_only_selected_object(tmp_path):
    from backend.studio.project_taxonomy import fixture_snapshot

    app = QApplication.instance() or QApplication([])
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    with Studio(workspace_for(tmp_path, session)) as studio:
        window = ClientWindow(studio, session, authority)
        try:
            descriptor, raw = fixture_snapshot(session)
            snapshot = window.taxonomy_cache.store(descriptor, raw)
            window._accept_taxonomy(descriptor, snapshot)
            identifier = studio.list_assets()[0]["id"]
            studio.bind_project_taxonomy(window.taxonomy_cache, descriptor, identifier, ["PL-LEAF"])
            saved = studio.save(identifier, 0, [
                {"id":"a","categoryId":"PL-HEALTHY","points":[[10,10],[40,10],[40,40],[10,40]]},
                {"id":"b","categoryId":"PL-DAMAGE","points":[[70,70],[100,70],[100,100],[70,100]]}
            ])
            window.load_asset(identifier)
            assert window.category.findData("class-1") == -1
            assert window.category.findData("PL-DAMAGE") >= 0
            assert window.category.itemText(window.category.findData("PL-DAMAGE")) == "PL-DAMAGE · Повреждение"
            assert window.object_list.item(1).text().startswith("2. PL-DAMAGE · Повреждение")
            assert window.project_category_picker.isEnabled()
            window.object_list.setCurrentRow(0)
            window.category.setCurrentIndex(window.category.findData("PL-DAMAGE"))
            window.reclassify_object()
            assert window.dirty
            assert [o["categoryId"] for o in window.canvas.objects] == ["PL-DAMAGE","PL-DAMAGE"]
            window.canvas.undo()
            assert [o["categoryId"] for o in window.canvas.objects] == ["PL-HEALTHY","PL-DAMAGE"]
            window.canvas.redo()
            window.save()
            assert studio.get_asset(identifier)["revision"] == saved["revision"]+1
            assert studio.get_asset(identifier)["objects"][1]["categoryId"] == "PL-DAMAGE"
        finally:
            if window.dirty:
                window.load_asset(identifier)
            window.close()
