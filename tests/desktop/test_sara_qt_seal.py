"""SEAL.3: Qt button/worker routes, deterministic modal responses; not physical UAT."""
from qt_worker_wait import worker_tick
import io
import time
import json

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox,QInputDialog,QDialog,QListWidget
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_video import demo_video
from backend.studio.service import DesktopStudio
from backend.studio.mock_outbox import MockOutbox
from backend.studio.db import transaction
from desktop.client_shell import ClientWindow
from desktop.preparation_dialog import PreparationDialog
from desktop.rotation_preview_dialog import RotationPreviewDialog
from test_user_journey_audit_r1 import click
from test_server_video_submission import require_ffmpeg
from test_sara_four_origins import mask

def wait(app,window,warnings,predicate=lambda:True):
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        app.processEvents()
        if warnings or (window._job is None and predicate()):break
        worker_tick(15)
    assert not warnings,warnings
    assert window._job is None and predicate(),"Qt worker or transition did not finish"

def select(widget,identifier,*,pair=False):
    for i in range(widget.count()):
        data=widget.item(i).data(Qt.ItemDataRole.UserRole)
        if (data[0] if pair else data)==identifier:
            widget.setCurrentRow(i)
            return
    pytest.fail("Missing UI item: "+identifier)

def classify(window,identifier):
    window.open_page(window.workspace_page)
    select(window.workspace_items,identifier)
    click(window.workspace_page,"Привязать классификатор / изменить метки материала")
    assert window.asset["id"]==identifier
    assert json.loads(window.studio.material_binding(identifier)["material_json"])==["PL-LEAF"]

def submit(app,window,identifier,warnings):
    window.open_page(window.outgoing)
    select(window.outgoing_items,identifier,pair=True)
    click(window.outgoing,"Подготовить пакет v2 · MOCK Image / Video")
    wait(app,window,warnings,lambda:window.pages.currentWidget() is window.outbox_page)
    job=next(j for j in window.outbox.jobs() if j["asset_id"]==identifier)
    assert job["state"]=="STAGED"
    preview=window.outbox.preview(job["id"])
    select(window.outbox_items,job["id"])
    click(window.outbox_page,"Отправить / сверить квитанцию")
    wait(app,window,warnings,lambda:window.pages.currentWidget() is window.history)
    row=next(j for j in window.outbox.jobs() if j["id"]==job["id"])
    assert row["state"]=="ACCEPTED"
    receipt=json.loads(row["receipt"])
    assert receipt["status"]=="MOCK_ACCEPTED" and receipt["reviewStatus"]=="PENDING_REVIEW"
    return job,receipt,preview

@pytest.mark.parametrize("origin",["LOCAL_IMAGE","LOCAL_VIDEO","SERVER_IMAGE","SERVER_VIDEO"])
def test_qt_sara_four_origins(tmp_path,monkeypatch,origin):
    import cv2
    local=origin.startswith("LOCAL")
    video=origin.endswith("VIDEO")
    if video:require_ffmpeg()
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    warnings=[]
    reviews=[]
    roi=(8,8,48,32)
    monkeypatch.setattr(QMessageBox,"warning",lambda *a,**k:warnings.append(str(a[-1])))
    monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:QMessageBox.StandardButton.Ok)
    def question(*args,**kwargs):
        if args[1]=="Проверка SARA":
            reviews.append(args[1])
            if len(reviews)==1:return QMessageBox.StandardButton.No
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox,"question",question)
    original_exec=QDialog.exec
    def modal(dialog):
        if dialog.windowTitle()=="Классификация материала":
            choices=dialog.findChild(QListWidget)
            assert choices is not None
            for i in range(choices.count()):
                item=choices.item(i)
                item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole)=="PL-LEAF" else Qt.CheckState.Unchecked)
            return QDialog.DialogCode.Accepted
        return original_exec(dialog)
    monkeypatch.setattr(QDialog,"exec",modal)
    def prepare(dialog):
        dialog.select_crop(*roi)
        dialog.render_preview()
        assert dialog.preview_sha and dialog.recipe.crop==roi
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(PreparationDialog,"exec",prepare)
    def accept_sara(dialog):
        assert all(not v.pixmap().isNull() for v in dialog.views)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(RotationPreviewDialog,"exec",accept_sara)

    with DesktopStudio(workspace) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            window.show()
            app.processEvents()
            window.open_page(window.incoming)
            if local:
                path=tmp_path/("local.mp4" if video else "local.png")
                if video:path.write_bytes(demo_video())
                else:
                    image=Image.new("RGB",(64,64),(40,100,180))
                    image.paste((180,50,30),(15,15,23,22));image.save(path)
                monkeypatch.setattr(QFileDialog,"getOpenFileNames",lambda *a,**k:([str(path)],""))
                click(window.incoming,"Импортировать локальные фото / видео (пакет)")
            else:
                window.media.setCurrentIndex(window.media.findData("VIDEO" if video else "IMAGE"))
                window.catalog.setCurrentRow(0)
                click(window.incoming,"Взять задание")
                click(window.incoming,"Получить выбранные MOCK-файлы")
            wait(app,window,warnings,lambda:window.pages.currentWidget() is window.transfers_page)
            root=window.asset
            root_bytes=studio.get_image(root["id"])
            window.open_page(window.taxonomy_page)
            click(window.taxonomy_page,"Получить и проверить классификатор MOCK")
            wait(app,window,warnings,lambda:window.taxonomy_descriptor is not None)
            classify(window,root["id"])
            assert not warnings,warnings
            assert window.prepare_btn.isEnabled()
            window.prepare_btn.click()
            wait(app,window,warnings,lambda:window.asset["id"]!=root["id"])
            base=window.asset
            assert base["parentId"]==root["id"] and (base["width"],base["height"])==(48,32)
            classify(window,base["id"])
            window.category.setCurrentIndex(window.category.findData("PL-DAMAGE"))
            app.processEvents()
            for point in ([5,5],[17,5],[17,14],[5,14]):
                p=window.canvas.map_point(point)
                QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=QPoint(round(p.x()),round(p.y())))
            window.finish.click()
            window.save_btn.click()
            assert not warnings,warnings
            assert len(window.asset["objects"])==1
            assert window.asset["objects"][0]["categoryId"]=="PL-DAMAGE"
            window.approve_btn.click()
            assert not warnings,warnings
            base=window.asset
            assert base["status"]=="APPROVED"
            if local:
                window.open_page(window.outgoing)
                select(window.outgoing_items,base["id"],pair=True)
                click(window.outgoing,"Зарегистрировать оригинал "+origin+" и взять MOCK-задание")
                wait(app,window,warnings)
            base_job,base_receipt,base_preview=submit(app,window,base["id"],warnings)
            window.open_page(window.editor_page)
            assert window.asset["id"]==base["id"]
            monkeypatch.setattr(QInputDialog,"getItem",lambda *a:("CUSTOM",True) if a[1]=="Source-Aware ROI Augmentation" else ("Только повороты",True))
            monkeypatch.setattr(QInputDialog,"getInt",lambda *a:(180,True))
            assert window.augment_btn.isEnabled()
            window.augment_btn.click()
            wait(app,window,warnings,lambda:window.asset["id"]!=base["id"])
            child=window.asset
            assert child["parentId"]==base["id"] and child["status"]=="DRAFT"
            classify(window,child["id"])
            window.approve_btn.click()
            assert window.asset["status"]=="DRAFT" and len(reviews)==1
            assert window.sara_review_btn.isChecked() and window.canvas.sara_area_visible
            assert not window.canvas.sara_new_area.isNull()
            window.sara_review_btn.setChecked(False)
            assert not window.canvas.sara_area_visible
            window.sara_review_btn.setChecked(True)
            assert window.canvas.sara_area_visible
            window.approve_btn.click()
            assert not warnings,warnings
            child=window.asset
            assert child["status"]=="APPROVED" and len(reviews)==2
            job,receipt,preview=submit(app,window,child["id"],warnings)
            meta=preview["documents"]["metadata.json"]
            assert meta["sourceOrigin"]==origin and meta["sara"]["baseReceiptId"]==base_receipt["receiptId"]
            assert meta["groupId"]==base_preview["documents"]["metadata.json"]["groupId"]
            np.testing.assert_array_equal(mask(preview),np.rot90(mask(base_preview),2))
            with Image.open(io.BytesIO(preview["image"])) as a,Image.open(io.BytesIO(base_preview["image"])) as b:
                np.testing.assert_array_equal(np.asarray(a),np.rot90(np.asarray(b),2))
            assert studio.get_image(root["id"])==root_bytes
            window.open_page(window.outbox_page)
            select(window.outbox_items,job["id"])
            assert not window.outbox_actions["send_staged"].isEnabled()
            assert window.outbox.send(job["id"])==receipt
            assert json.loads(next(j for j in window.outbox.jobs() if j["id"]==job["id"])["receipt"])==receipt
        finally:
            if window._job is not None:
                window._job.wait();app.processEvents()
            window.dirty=False
            window.close()
    with DesktopStudio(workspace) as studio:
        assert MockOutbox(studio,session,authority).send(job["id"])==receipt
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==2


def test_disabled_feedback_ignores_non_mouse_events_before_widget_access(monkeypatch):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget, QLabel
    from desktop import studio_icons
    app=QApplication.instance() or QApplication([])
    root=QWidget()
    status=QLabel(root)
    feedback=studio_icons.DisabledActionFeedback(root,lambda button:"disabled",status)
    try:
        with monkeypatch.context() as patch:
            def unexpected_validation(obj):
                pytest.fail("Unrelated event must not inspect widget validity")
            patch.setattr(studio_icons,"isValid",unexpected_validation)
            for kind in (QEvent.Type.DeferredDelete,QEvent.Type.ChildRemoved,QEvent.Type.Timer):
                assert feedback.eventFilter(root,QEvent(kind)) is False
    finally:
        app.removeEventFilter(feedback)
        root.close()
