"""Native Qt integration; actual CV, injected model unless opt-in real runtime."""
import hashlib,io,os,time
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from backend.studio.service import Studio
from backend.studio.segmentation import ImageIdentity,Proposal
from backend.studio.smart_contour import detect_prompts
from backend.studio.smart_contour_geometry import polygon_or_rle
from backend.studio.geometry import coco_stats
from pycocotools import mask as cm
from desktop.app import StudioWindow

def png_for(rgb):
    f=io.BytesIO();Image.fromarray(rgb).save(f,format="PNG");return f.getvalue()

def test_roi_mapping_and_original():
    import cv2
    rgb=np.full((256,256,3),150,np.uint8);cv2.line(rgb,(90,40),(170,205),(30,30,30),3)
    raw=png_for(rgb);identity=ImageIdentity("a",hashlib.sha256(raw).hexdigest(),0,256,256)
    rows=detect_prompts(identity,raw,"CRACK",search_box=(80,20,180,230))
    assert rows
    assert all(80<=x<180 and 20<=y<230 for _,_,p in rows for x,y,l in p.points)
    assert hashlib.sha256(raw).hexdigest()==identity.sha256
    with pytest.raises(ValueError):detect_prompts(identity,raw+b"x")
    with pytest.raises(ValueError):detect_prompts(identity,raw,search_box=(0,0,5,5))

@pytest.mark.parametrize("shape",["rect","hole","diagonal","thin","disconnected"])
def test_geometry_exact(shape):
    m=np.zeros((64,64),np.uint8);m[10:40,10:40]=1
    if shape=="hole":m[20:25,20:25]=0
    if shape=="diagonal":m[:]=0;np.fill_diagonal(m,1)
    if shape=="thin":m[40:58,20]=1
    if shape=="disconnected":m[45:50,45:50]=1
    obj=polygon_or_rle(m,identifier="obj",category="custom")
    assert obj["id"]=="obj" and obj["categoryId"]=="custom"
    assert np.array_equal(cm.decode(coco_stats(obj,64,64)["rle"]),m)
    if shape=="rect":assert obj.get("geometryType")!="MASK"
    if shape in ("hole","diagonal","disconnected"):assert obj["geometryType"]=="MASK"

def idle(window):
    deadline=time.monotonic()+(400 if os.environ.get("MLF_SC_ACTUAL_MODEL") else 10)
    while time.monotonic()<deadline:
        QApplication.processEvents()
        if window._job is None:return
        # Yield the GIL to the Python worker; keep the original deadline.
        time.sleep(.01)
    pytest.fail(f"Smart Contour job timeout: {window.status.text()}")

def exercise(tmp_path,monkeypatch,model=None):
    app=QApplication.instance() or QApplication([])
    studio=Studio(tmp_path/"work");window=StudioWindow(studio);window.show();app.processEvents()
    errors=[];monkeypatch.setattr(window,"show_error",lambda error:errors.append(str(error)))
    try:
        rgb=np.full((256,256,3),180,np.uint8);rgb[55:200,75:180]=40
        path=tmp_path/"fixture.png";path.write_bytes(png_for(rgb))
        asset=studio.import_file(path);window.load_asset(asset["id"])
        original=studio.get_image(asset["id"])
        window.sc_profile.setCurrentIndex(window.sc_profile.findData("SILHOUETTE"))
        if model:
            index=window.ai_model.findData(model)
            assert index>=0, f"Requested actual model {model!r} is not admitted to this source test profile"
            window.ai_model.setCurrentIndex(index)
            assert window.ai_model.currentData()==model
        else:
            def predict(model,checkpoint,identity,png,category,prompts,refine,control):
                # Synthetic adapter: satisfy generated prompt coordinates without claiming quality.
                m=np.zeros((identity.height,identity.width),np.uint8);m[55:200,75:180]=1
                for x,y,l in prompts.points:m[int(y),int(x)]=l
                return Proposal.from_mask(identity,category,m,model,"TEST_ONLY",.8)
            monkeypatch.setattr(window.sam,"predict",predict)
        from PySide6.QtCore import Qt
        assert window.sc_toolbar.isVisible() and window.sc_toolbar.isEnabled()
        QTest.mouseClick(window.sc_toolbar,Qt.MouseButton.LeftButton);app.processEvents()
        assert window.sc_detect.isVisible() and window.sc_detect.isEnabled()
        QTest.mouseClick(window.sc_detect,Qt.MouseButton.LeftButton);idle(window)
        assert not errors and window.sc_select.count()>0 and studio.get_asset(asset["id"])["revision"]==0
        window.sc_select.setCurrentIndex(0)
        assert window.canvas.ai_points and window.canvas.ai_box and window.ai_run.isEnabled()
        window.ai_run.click();idle(window)
        assert not errors and window.ai_proposal is not None
        assert studio.get_asset(asset["id"])["revision"]==0
        window.ai_accept.click()
        assert not errors and window.asset["revision"]==1 and window.asset["status"]=="DRAFT"
        evidence=studio.ai_provenance(asset["id"],1)[0]
        assert evidence["promptSource"]=="SMART_CONTOUR_V2_1" and evidence["matchesAcceptedObject"]
        assert studio.get_image(asset["id"])==original and window.sc_select.count()==0
        window.load_asset(asset["id"])
        assert len(window.canvas.objects)==1
    finally:
        if window._job:
            window._job.control.cancel();window._job.wait(10000);app.processEvents()
        window.dirty=False;window.close()

def test_native_smart_contour(tmp_path,monkeypatch):
    exercise(tmp_path,monkeypatch)

def test_actual_runtime_smart_contour(tmp_path,monkeypatch):
    model=os.environ.get("MLF_SC_ACTUAL_MODEL")
    if not model:pytest.skip("Explicit actual model matrix only")
    exercise(tmp_path,monkeypatch,model)


def test_no_candidate_reset_and_unbound_project(tmp_path,monkeypatch):
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from desktop.client_shell import ClientWindow
    from desktop import smart_contour_ui
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority");session=MockSession("annotator-a","plants")
    path=tmp_path/"blank.png";path.write_bytes(png_for(np.full((128,128,3),120,np.uint8)))
    with Studio(workspace_for(authority.root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        try:
            asset=studio.import_file(path);window.load_asset(asset["id"])
            window.open_page(window.editor_page);window.show();app.processEvents()
            assert not window.sc_detect.isEnabled()
            smart_contour_ui.detect(window)
            assert window._job is None and not window.sc_candidates
        finally: window.close()
    with Studio(tmp_path/"standalone") as studio:
        window=StudioWindow(studio)
        try:
            asset=studio.import_file(path);window.load_asset(asset["id"])
            window.show();app.processEvents()
            window.sc_detect.click();idle(window)
            assert window.sc_select.count()==0 and window.ai_proposal is None
            assert not window.ai_accept.isEnabled() and studio.get_asset(asset["id"])["revision"]==0
            assert "нет кандидатов" in window.status.text()
        finally: window.close()


@pytest.mark.parametrize("orientation",["vertical","horizontal","diagonal"])
@pytest.mark.parametrize("width",[1,2,3,5])
@pytest.mark.parametrize("value",[35,235])
def test_axis_aligned_thin_crack_recovery(orientation,width,value):
    import cv2 as cv
    from backend.studio.smart_contour import proposals
    rgb=np.full((256,256,3),150,np.uint8); gt=np.zeros((256,256),np.uint8)
    p,q={"vertical":((128,30),(128,225)),"horizontal":((30,128),(225,128)),
         "diagonal":((50,40),(205,215))}[orientation]
    cv.line(gt,p,q,1,width); rgb[gt>0]=value
    rows=proposals(rgb,"CRACK")
    assert rows
    union=np.logical_or.reduce([m for m,_,_ in rows])
    assert np.count_nonzero(union & gt.astype(bool))/gt.sum()>=.95

def test_project_bound_smart_contour_edit_export(tmp_path,monkeypatch):
    import copy,json,zipfile
    from PySide6.QtCore import Qt
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.project_taxonomy import fixture_snapshot
    from backend.studio.service import DesktopStudio
    from backend.studio.preparation import Recipe
    from backend.studio.semantic_export import export_semantic_revision
    from desktop.client_shell import ClientWindow
    app=QApplication.instance() or QApplication([])
    authority=MockCatalog(tmp_path/"authority"); session=MockSession("annotator-a","plants")
    with DesktopStudio(workspace_for(authority.root,session)) as studio:
        window=ClientWindow(studio,session,authority)
        errors=[];monkeypatch.setattr(window,"show_error",lambda error:errors.append(str(error)))
        try:
            window.resize(1400,850);window.show();window.open_page(window.editor_page);app.processEvents()
            rgb=np.full((320,320,3),180,np.uint8);rgb[87:232,107:212]=40
            path=tmp_path/"source.png";path.write_bytes(png_for(rgb))
            root=studio.import_file(path);root_bytes=studio.get_image(root["id"])
            window.load_asset(root["id"]);assert not window.sc_detect.isEnabled()
            desc,raw=fixture_snapshot(session)
            window._accept_taxonomy(desc,window.taxonomy_cache.store(desc,raw))
            studio.bind_project_taxonomy(window.taxonomy_cache,desc,root["id"],["PL-LEAF"])
            base=studio.prepare_image(root["id"],0,Recipe(crop=(32,32,256,256)))
            studio.set_material_categories(window.taxonomy_cache,base["id"],base["revision"],["PL-LEAF"])
            window.load_asset(base["id"])
            initial=window.asset["revision"]; canonical=studio.get_image(base["id"])
            window.category.setCurrentIndex(window.category.findData("PL-DAMAGE"))
            assert window.category.currentData()=="PL-DAMAGE"
            window.sc_profile.setCurrentIndex(window.sc_profile.findData("SILHOUETTE"))
            # Actual CV and Qt; deterministic model stub is explicitly not a SAM quality test.
            def predict(model,checkpoint,identity,png,category,prompts,refine,control):
                mask=np.zeros((identity.height,identity.width),np.uint8);mask[55:200,75:180]=1
                # A rectangle fixture must already satisfy the automatic points;
                # do not modify ground truth to make the test pass.
                from backend.studio.segmentation import consistent_mask
                assert consistent_mask(mask,identity,prompts)
                return Proposal.from_mask(identity,category,mask,model,"TEST_ONLY",.8)
            monkeypatch.setattr(window.sam,"predict",predict)
            QTest.mouseClick(window.sc_toolbar,Qt.MouseButton.LeftButton)
            QTest.mouseClick(window.sc_detect,Qt.MouseButton.LeftButton);idle(window)
            assert not errors and window.sc_select.count()>0
            assert studio.get_asset(base["id"])["revision"]==initial
            window.sc_select.setCurrentIndex(0)
            window.ai_run.click();idle(window)
            assert not errors and window.ai_proposal is not None
            window.ai_reject.click();assert window.ai_proposal is None
            assert not window.ai_accept.isEnabled() and studio.get_asset(base["id"])["revision"]==initial
            window.sc_detect.click();idle(window);window.sc_select.setCurrentIndex(0)
            window.ai_run.click();idle(window);window.ai_accept.click()
            assert not errors and window.asset["revision"]==initial+1 and window.asset["status"]=="DRAFT"
            obj=window.canvas.objects[0];assert obj["categoryId"]=="PL-DAMAGE" and "maskRle" not in obj
            evidence=studio.ai_provenance(base["id"],initial+1)[0]
            assert evidence["promptSource"]=="SMART_CONTOUR_V2_1" and evidence["matchesAcceptedObject"]
            window.object_list.setCurrentRow(0);window.select_tool("MOVE")
            original=copy.deepcopy(window.canvas.objects)
            vertex=original[0]["points"][0]
            window.canvas.move_vertex(0,[vertex[0]+2,vertex[1]+2])
            edited=copy.deepcopy(window.canvas.objects);assert edited!=original and window.dirty
            window.undo_btn.click();assert window.canvas.objects==original
            window.redo_btn.click();assert window.canvas.objects==edited
            window.save_btn.click();assert not errors and window.asset["objects"]==edited
            window.approve_btn.click();assert not errors and window.asset["status"]=="APPROVED"
            revision=window.asset["revision"]
            archive=export_semantic_revision(studio,base["id"],revision)
            with zipfile.ZipFile(io.BytesIO(archive)) as z:
                coco=json.loads(z.read("instances.json"));meta=json.loads(z.read("metadata.json"))
                assert z.read("images/"+base["id"]+".png")==canonical
            ann=coco["annotations"][0];assert len(coco["annotations"])==1 and ann["category_id"]==2
            encoded=cm.merge(cm.frPyObjects(ann["segmentation"],256,256))
            expected=coco_stats(edited[0],256,256)
            assert np.array_equal(cm.decode(encoded),cm.decode(expected["rle"]))
            assert ann["area"]==expected["area"] and ann["bbox"]==expected["bbox"]
            assert meta["annotationRevision"]==revision and meta["serverAccepted"] is False
            assert studio.get_image(root["id"])==root_bytes and studio.get_image(base["id"])==canonical
            window.load_asset(base["id"]);assert window.canvas.objects==edited
        finally:
            if window._job:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            window.dirty=False;window.close()

@pytest.mark.parametrize("boundary",["callback","selection"])
def test_smart_contour_context_change_discards_candidates(tmp_path,monkeypatch,boundary):
    """Controlled worker result, existing Qt selection, no model-quality claim."""
    from desktop import smart_contour_ui
    from backend.studio.segmentation import Prompts
    app=QApplication.instance() or QApplication([])
    with Studio(tmp_path/"smart-context") as studio:
        window=StudioWindow(studio);jobs=[];errors=[]
        monkeypatch.setattr(window,"show_error",lambda e:errors.append(str(e)))
        monkeypatch.setattr(window,"start_job",lambda label,operation,success,**kw:jobs.append(success))
        try:
            window.show();app.processEvents()
            window.load_asset("demo-image")
            smart_contour_ui.detect(window)
            assert len(jobs)==1
            identity,_=studio.segmentation_input("demo-image")
            rows=(("SILHOUETTE",.8,Prompts(((20.,20.,1),),(10.,10.,40.,40.))),)
            if boundary=="callback":
                window._ai_epoch+=1
                jobs[0]((identity,rows))
            else:
                jobs[0]((identity,rows))
                assert window.sc_candidates==rows
                window._ai_epoch+=1
                smart_contour_ui.select(window,0)
            assert not window.sc_candidates and not window.canvas.ai_points
            assert window.canvas.ai_box is None and window.ai_proposal is None
            assert studio.get_asset("demo-image")["revision"]==0 and not errors
        finally:
            window.dirty=False;window.close();app.processEvents()

def test_pending_smart_contour_option_revert_discards_result(tmp_path,monkeypatch):
    from desktop import smart_contour_ui
    from backend.studio.segmentation import Prompts
    app=QApplication.instance() or QApplication([])
    with Studio(tmp_path/"smart-options") as studio:
        window=StudioWindow(studio);jobs=[];errors=[]
        monkeypatch.setattr(window,"show_error",lambda e:errors.append(str(e)))
        monkeypatch.setattr(window,"start_job",lambda label,operation,success,**kw:jobs.append(success))
        try:
            window.show();app.processEvents();window.load_asset("demo-image")
            smart_contour_ui.detect(window)
            assert len(jobs)==1
            initial=window.sc_sensitivity.value()
            window.sc_sensitivity.setValue(initial+.1)
            window.sc_sensitivity.setValue(initial)
            identity,_=studio.segmentation_input("demo-image")
            rows=(("SILHOUETTE",.8,Prompts(((20.,20.,1),),(10.,10.,40.,40.))),)
            jobs[0]((identity,rows))
            assert not window.sc_candidates and not errors
            assert studio.get_asset("demo-image")["revision"]==0
        finally:
            window.dirty=False;window.close();app.processEvents()
