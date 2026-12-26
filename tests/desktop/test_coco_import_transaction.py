from qt_worker_wait import worker_tick
import json
import sqlite3
import pytest
from PIL import Image
from backend.studio.service import Studio,ConflictError
from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.project_taxonomy import TaxonomyCache,fixture_snapshot


def document():
    return json.dumps({"images":[{"id":1,"file_name":"canonical.png","width":30,"height":20}],
        "categories":[{"id":7,"name":"Лист"}],
        "annotations":[{"id":11,"image_id":1,"category_id":7,"iscrowd":0,
            "segmentation":[[1,1,6,1,6,4,1,4]],"bbox":[1,1,5,3],"area":15}]}).encode()


@pytest.fixture
def material(tmp_path):
    authority=MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    studio=Studio(workspace_for(authority.root,session))
    studio.enable_project_workflow(session.project_id,session.user_id)
    path=tmp_path/"image.png"
    Image.new("RGB",(30,20),(20,40,60)).save(path)
    asset=studio.import_file(path)
    cache=TaxonomyCache(studio,session,authority)
    descriptor,raw=fixture_snapshot(session)
    cache.store(descriptor,raw)
    studio.bind_project_taxonomy(cache,descriptor,asset["id"],["PL-LEAF"])
    args=(asset["id"],0,document(),studio.get_image(asset["id"]),1,{7:"PL-DAMAGE"})
    try:
        yield studio,asset,args
    finally:
        studio.close()


def test_transaction_and_immutable_provenance(material):
    studio,asset,args=material
    p=studio.preview_coco_import(*args)
    assert p["canCommit"] and studio.get_asset(asset["id"])["revision"]==0
    saved=studio.commit_coco_import(*args,p["previewSha256"],confirmed=True)
    assert saved["revision"]==1 and saved["status"]=="DRAFT"
    assert saved["objects"]==p["objects"] and saved["groupId"]==asset["groupId"]
    e=studio.coco_import_evidence(asset["id"],1)
    assert e["mapping"][0]["externalId"]==11 and e["documentSha256"]==p["documentSha256"]
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(studio.db_path,write=True) as db:
            db.execute("DELETE FROM coco_import_events WHERE asset_id=?",(asset["id"],))
    with pytest.raises(ConflictError):
        studio.commit_coco_import(*args,p["previewSha256"],confirmed=True)


@pytest.mark.parametrize("case",["pixels","mapping","confirmation","preview","extra","rollback"])
def test_import_reject_or_roll_back(material,case):
    studio,asset,args=material
    p=studio.preview_coco_import(*args)
    edited=list(args)
    token=p["previewSha256"]
    confirmed=True
    def abort(): raise RuntimeError("cancel before publication")
    before=lambda:None
    if case=="pixels": edited[3]=args[3]+b"changed"
    if case=="mapping": edited[5]={7:"foreign"}
    if case=="confirmation": confirmed=False
    if case=="preview": token="0"*64
    if case=="extra":
        doc=json.loads(args[2]);doc["annotations"][0]["custom"]="not silently dropped"
        edited[2]=json.dumps(doc).encode()
    if case=="rollback": before=abort
    with pytest.raises((ValueError,RuntimeError)):
        studio.commit_coco_import(*edited,token,confirmed=confirmed,before_commit=before)
    assert studio.get_asset(asset["id"])["revision"]==0
    assert studio.coco_import_evidence(asset["id"],1) is None

@pytest.mark.parametrize("confirm",[True,False])
def test_actual_qt_coco_entry_mapping_and_confirmation(material,tmp_path,monkeypatch,confirm):
    """Real window, button, worker, modal confirmation and persistence.
    Native file chooser and selection inputs are deterministic test boundaries.
    """
    import time
    from PySide6.QtCore import Qt,QTimer,QCoreApplication,QEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QFileDialog,QInputDialog,QMessageBox
    from desktop.client_shell import ClientWindow
    studio,asset,args=material
    authority=MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    app=QApplication.instance() or QApplication([])
    window=ClientWindow(studio,session,authority)
    raw=tmp_path/"external.json";raw.write_bytes(args[2])
    image=tmp_path/"canonical.png";image.write_bytes(args[3])
    paths=iter((str(raw),str(image)))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *_:(next(paths),""))
    seen=[]
    def choose(parent,title,label,items,*unused):
        seen.append(title)
        if title=="COCO image": return items[0],True
        assert items[0]=="— Выберите класс —"
        return next(x for x in items if x.endswith("[PL-DAMAGE]")),True
    monkeypatch.setattr(QInputDialog,"getItem",choose)
    errors=[]
    monkeypatch.setattr(window,"show_error",lambda exc:errors.append(str(exc)))
    original_exec=QMessageBox.exec
    clicked=[]
    def modal(box):
        # macOS may intentionally suppress QMessageBox window titles.
        assert box.objectName()=="coco_import_confirmation"
        assert "Подтвердите соответствие" in box.text()
        def act():
            clicked.append(True)
            QTest.mouseClick(box.button(QMessageBox.StandardButton.Yes if confirm else
                                        QMessageBox.StandardButton.No),Qt.MouseButton.LeftButton)
        QTimer.singleShot(0,act)
        return original_exec(box)
    monkeypatch.setattr(QMessageBox,"exec",modal)
    try:
        window.show()
        window.load_asset(asset["id"])
        window.open_page(window.editor_page)
        app.processEvents()
        assert window.coco_import_btn.isEnabled()
        QTest.mouseClick(window.coco_import_btn,Qt.MouseButton.LeftButton)
        deadline=time.monotonic()+20
        while (window._job is not None or not clicked) and time.monotonic()<deadline:
            worker_tick(20)
        assert window._job is None and clicked and not errors,errors
        assert seen==["COCO image","Сопоставление класса"]
        saved=studio.get_asset(asset["id"])
        assert saved["revision"]==int(confirm) and saved["status"]=="DRAFT"
        assert bool(saved["objects"]) is confirm
        assert bool(studio.coco_import_evidence(asset["id"],1)) is confirm
        assert window.asset["revision"]==int(confirm)
    finally:
        window.dirty=False
        window.canvas.cancel_pending()
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        app.processEvents()
