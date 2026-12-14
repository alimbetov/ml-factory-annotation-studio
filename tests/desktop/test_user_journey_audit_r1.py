"""Hybrid Qt user journey and explicit LIVE fault-state characterization.

Synthetic media only. GUI actions use real button signals, file/confirmation
dialogs are deterministic; preparation/annotation use Studio APIs. Not physical
UAT, AI quality or actual deployed HTTPS acceptance.
"""
import io
import json
import time
import zipfile

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton
from pycocotools.coco import COCO

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_video import demo_video
from backend.studio.mock_review import MockReview
from backend.studio.preparation import Recipe
from backend.studio.project_taxonomy import fixture_snapshot
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow
from desktop.exchange_download import download_source
from desktop.exchange_outbox import ExchangeOutbox
from test_exchange_download import API, Storage, context
from test_exchange_outbox import UploadAPI, Uploader
from test_server_video_submission import require_ffmpeg


def click(page, label):
    buttons=[b for b in page.findChildren(QPushButton) if b.text()==label]
    assert len(buttons)==1, label
    assert buttons[0].isEnabled(), label
    buttons[0].click()


def finish(app, window):
    assert window._job is not None, "Expected actual Qt worker"
    deadline=time.monotonic()+90
    while window._job is not None and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)
    assert window._job is None, "Qt worker timeout"
    app.processEvents()


@pytest.mark.parametrize("origin",["LOCAL_IMAGE","LOCAL_VIDEO","SERVER_IMAGE","SERVER_VIDEO"])
def test_hybrid_user_journey_four_origins(tmp_path,monkeypatch,origin):
    video=origin.endswith("VIDEO")
    local=origin.startswith("LOCAL")
    if video:
        require_ffmpeg()
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority")
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    warnings=[]
    monkeypatch.setattr(QMessageBox,"warning",lambda *a,**k:warnings.append(str(a[-1])))
    monkeypatch.setattr(QMessageBox,"question",lambda *a,**k:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox,"information",lambda *a,**k:QMessageBox.StandardButton.Ok)
    with Studio(workspace) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            window.show()
            app.processEvents()
            window.open_page(window.incoming)
            if local:
                path=tmp_path/("input.mp4" if video else "input.png")
                if video:
                    path.write_bytes(demo_video())
                else:
                    Image.new("RGB",(64,64),(42,101,180)).save(path)
                monkeypatch.setattr(QFileDialog,"getOpenFileNames",lambda *a,**k:([str(path)],""))
                click(window.incoming,"Импортировать локальные фото / видео (пакет)")
            else:
                window.media.setCurrentIndex(window.media.findData("VIDEO" if video else "IMAGE"))
                window.catalog.setCurrentRow(0)
                click(window.incoming,"Взять задание")
                click(window.incoming,"Получить выбранные MOCK-файлы")
            finish(app,window)
            assert not warnings, warnings
            assert window.pages.currentWidget() is window.transfers_page
            root=window.asset
            descriptor,raw=fixture_snapshot(session)
            window._accept_taxonomy(descriptor,window.taxonomy_cache.store(descriptor,raw))
            studio.bind_project_taxonomy(window.taxonomy_cache,descriptor,root["id"],["PL-LEAF"])
            asset=studio.prepare_image(root["id"],root["revision"],Recipe(output=(128,128),fit="LETTERBOX"))
            studio.set_material_categories(window.taxonomy_cache,asset["id"],0,["PL-LEAF"])
            draft=studio.save(asset["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
                         "points":[[5,5],[20,5],[20,20],[5,20]]}])
            approved=studio.approve_mock(asset["id"],draft["revision"])
            window.load_asset(asset["id"])
            window.open_page(window.outgoing)
            row=next(i for i in range(window.outgoing_items.count())
                     if window.outgoing_items.item(i).data(Qt.ItemDataRole.UserRole)[0]==asset["id"])
            window.outgoing_items.setCurrentRow(row)
            if local:
                click(window.outgoing,"Зарегистрировать оригинал "+origin+" и взять MOCK-задание")
                finish(app,window)
                assert not warnings, warnings
                window.open_page(window.outgoing)
                window.outgoing_items.setCurrentRow(row)
            click(window.outgoing,"Подготовить пакет v2 · MOCK Image / Video")
            finish(app,window)
            assert not warnings, warnings
            assert window.pages.currentWidget() is window.outbox_page
            jobs=window.outbox.jobs()
            assert len(jobs)==1 and jobs[0]["state"]=="STAGED"
            job=jobs[0]
            preview=window.outbox.preview(job["id"])
            assert preview["documents"]["metadata.json"]["sourceOrigin"]==origin
            coco=COCO()
            coco.dataset=preview["documents"]["instances.coco.json"]
            coco.createIndex()
            assert len(coco.imgs)==len(coco.anns)==1
            ann=next(iter(coco.anns.values()))
            assert int(coco.annToMask(ann).sum())==ann["area"]>0
            with Image.open(io.BytesIO(preview["image"])) as decoded:
                assert decoded.size==(128,128)
            window.outbox_items.setCurrentRow(0)
            click(window.outbox_page,"Отправить / сверить квитанцию")
            finish(app,window)
            assert not warnings, warnings
            assert window.pages.currentWidget() is window.history
            accepted=window.outbox.jobs()[0]
            receipt=json.loads(accepted["receipt"])
            assert receipt["status"]=="MOCK_ACCEPTED"
            assert accepted["state"]=="ACCEPTED"
            window.receipt_list.setCurrentRow(0)
            assert receipt["receiptId"] in window.history_detail.toPlainText()
            assert "PENDING_REVIEW" in window.receipt_list.item(0).text()
            window.open_page(window.outbox_page)
            window.outbox_items.setCurrentRow(0)
            assert not window.outbox_actions["send_staged"].isEnabled()
            # Accepted rows no longer expose resend. Retain direct replay proof.
            assert window.outbox.send(job["id"])==receipt
            assert not warnings, warnings
            assert json.loads(window.outbox.jobs()[0]["receipt"])==receipt
            review=MockReview(authority)
            assert review.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                                 "APPROVED","")["decision"]=="APPROVED"
            window.open_page(window.history)
            assert "APPROVED" in window.receipt_list.item(0).text()
        finally:
            if window._job is not None:
                window._job.wait()
                app.processEvents()
            if window.dirty:
                window.load_asset(window.asset["id"])
            window.close()
    with Studio(workspace) as studio:
        from backend.studio.mock_outbox import MockOutbox
        assert MockOutbox(studio,session,authority).send(job["id"])==receipt
    with transaction(authority.db) as db:
        assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0]==1


def test_live_partial_cache_recovers_verified_bytes(tmp_path):
    """Recreate persistent partial cache; revalidate before recovery."""
    api=API()
    ctx=context(api)
    storage=Storage(api.raw)
    path,_=download_source(api,storage,ctx,tmp_path,"source1",1)
    # Recreate the persistent state after the data link but before mapping link.
    path.with_suffix(".json").unlink()
    assert download_source(api,storage,ctx,tmp_path,"source1",1)[0]==path
    assert path.with_suffix(".json").is_file()
    assert path.read_bytes()==api.raw
    assert api.grants==1


def test_live_orphan_stage_recovers_exact_request(tmp_path):
    """Recreate state after directory rename and before SQL commit."""
    api=UploadAPI()
    ctx=context(api)
    storage=Uploader(api)
    source=tmp_path/"input.png"
    source.write_bytes(api.raw)
    outbox=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    operation=outbox.stage_raw(source,"local-1","image/png",confirmed=True)
    with transaction(outbox.db,write=True) as db:
        db.execute("DELETE FROM exchange_jobs WHERE operation_id=?",(operation,))
    reopened=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    assert reopened.stage_raw(source,"local-1","image/png",confirmed=True)==operation
    assert reopened.jobs()[0]["state"]=="STAGED" and storage.count==0 and api.reserves==0
    api.lose_once=False
    assert reopened.run(operation)["status"]=="REGISTERED"
    assert reopened.run(operation)["status"]=="REGISTERED"
    assert storage.count==api.reserves==api.completes==1


def test_live_partial_cache_tamper_and_mapping_only(tmp_path):
    api=API();ctx=context(api);storage=Storage(api.raw)
    path,_=download_source(api,storage,ctx,tmp_path,"source1",1)
    mapping=path.with_suffix(".json")
    saved=mapping.read_bytes()
    mapping.unlink()
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError,match="corrupted"):
        download_source(api,storage,ctx,tmp_path,"source1",1)
    assert not mapping.exists()
    path.unlink()
    mapping.write_bytes(saved)
    assert download_source(api,storage,ctx,tmp_path,"source1",1)[0]==path
    assert path.read_bytes()==api.raw and api.grants==2


def test_live_orphan_stage_tamper_is_not_adopted(tmp_path):
    api=UploadAPI();ctx=context(api);storage=Uploader(api)
    source=tmp_path/"input.png";source.write_bytes(api.raw)
    outbox=ExchangeOutbox(tmp_path/"outbox",ctx,api,storage)
    operation=outbox.stage_raw(source,"local-1","image/png",confirmed=True)
    with transaction(outbox.db,write=True) as db:
        db.execute("DELETE FROM exchange_jobs WHERE operation_id=?",(operation,))
    target=outbox.root/operation
    (target/"extra.txt").write_text("unexpected")
    with pytest.raises(ValueError,match="inventory"):
        outbox.stage_raw(source,"local-1","image/png",confirmed=True)
    (target/"extra.txt").unlink()
    (target/"original.png").write_bytes(b"wrong")
    with pytest.raises(ValueError,match="changed"):
        outbox.stage_raw(source,"local-1","image/png",confirmed=True)
    assert outbox.jobs()==[] and storage.count==api.reserves==0
