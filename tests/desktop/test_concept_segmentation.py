"""Contract and native developer route tests; no real CUDA or SAM3 claim."""
import hashlib,io,time
import numpy as np
import pytest
from PIL import Image
from backend.studio.concept_segmentation import ConceptPrompt,batch_from_masks,SAM3_MODEL,MAX_INSTANCES
from backend.studio.segmentation import ImageIdentity
from backend.studio.service import Studio,ConflictError
from backend.studio.segmentation_registry import CONCEPT_ENGINES,create_engine

SHA="a"*64

def fixture():
    pixels=np.zeros((64,80,3),np.uint8)
    pixels[8:20,10:30]=180;pixels[35:50,40:60]=180
    f=io.BytesIO();Image.fromarray(pixels).save(f,format="PNG")
    masks=np.zeros((2,1,64,80),bool);masks[0,0,8:20,10:30]=1;masks[1,0,35:50,40:60]=1
    return f.getvalue(),masks

def test_contract_multiple_and_empty():
    png,masks=fixture();im=ImageIdentity("a",hashlib.sha256(png).hexdigest(),0,80,64)
    p=ConceptPrompt(text="rectangle")
    b=batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks,np.array([.75,.9]))
    assert len(b.proposals)==2 and b.proposals[0].score==.9
    assert b.proposals[0].proposal_id!=b.proposals[1].proposal_id
    empty=batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks[:0],np.array([]))
    assert not empty.proposals
    assert not CONCEPT_ENGINES[SAM3_MODEL].commercial_admitted
    with pytest.raises(ValueError):create_engine(SAM3_MODEL)
    with pytest.raises(ValueError):batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks,np.array([.4,.9]))
    with pytest.raises(ValueError):batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks,np.array([.8,np.nan]))
    with pytest.raises(ValueError):batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks.astype(float),np.array([.8,.9]))
    with pytest.raises(ValueError):batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks[:,:,:,:-1],np.array([.8,.9]))
    with pytest.raises(ValueError):batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,np.repeat(masks[:1],MAX_INSTANCES+1,0),np.full(MAX_INSTANCES+1,.9))

@pytest.mark.parametrize("p",[ConceptPrompt(),ConceptPrompt(text=" "),ConceptPrompt(text="x\n"),ConceptPrompt(text="x",example_box=(1,1,2,2)),ConceptPrompt(example_box=(0,0,99,30)),ConceptPrompt(text="x",threshold=float("nan"))])
def test_bad_prompts(p):
    with pytest.raises(ValueError):p.validate(ImageIdentity("a",SHA,0,80,64))

def test_visual_and_exact_revision_acceptance(tmp_path):
    png,masks=fixture();path=tmp_path/"photo.png";path.write_bytes(png)
    with Studio(tmp_path/"studio") as studio:
        asset=studio.import_file(path);im,raw=studio.segmentation_input(asset["id"])
        p=ConceptPrompt(example_box=(10,8,30,20))
        batch=batch_from_masks(im,"class-1",SAM3_MODEL,SHA,p,masks,np.array([.8,.9]))
        with pytest.raises(ValueError):studio.accept_proposal(batch.proposals[0])
        assert studio.get_asset(asset["id"])["revision"]==0
        result=studio.accept_proposal(batch.proposals[0],concept_prompt=p)
        assert result["revision"]==1 and result["status"]=="DRAFT"
        assert len(result["objects"])==1 and studio.get_image(asset["id"])==raw
        ev=studio.ai_provenance(asset["id"],1)[0]
        assert ev["conceptPrompt"]["exampleBox"]==[10,8,30,20] and ev["matchesAcceptedObject"]
        with pytest.raises(ConflictError):studio.accept_proposal(batch.proposals[1],concept_prompt=p)
        assert studio.get_asset(asset["id"])["revision"]==1

def test_native_concept_developer_only(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from desktop.app import StudioWindow
    from desktop import concept_ui
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv("MLF_SAM3_DEV","1")
    monkeypatch.setattr(concept_ui,"config",lambda:{"expected_sha":SHA})
    png,masks=fixture();path=tmp_path/"photo.png";path.write_bytes(png)
    with Studio(tmp_path/"studio") as studio:
        window=StudioWindow(studio);errors=[]
        monkeypatch.setattr(window,"show_error",lambda e:errors.append(str(e)))
        def predict(config,im,raw,category,prompt,control):
            return batch_from_masks(im,category,SAM3_MODEL,SHA,prompt,masks,np.array([.8,.9]))
        monkeypatch.setattr(window.sam,"predict_concepts",predict)
        def idle():
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                QApplication.processEvents()
                if window._job is None:return
                time.sleep(.01)
            pytest.fail(f"Concept worker timeout: {window.status.text()}")
        try:
            asset=studio.import_file(path);window.load_asset(asset["id"]);window.show();app.processEvents()
            window.concept_text.setText("rectangle");window.concept_run.click();idle()
            assert not errors and window.concept_select.count()==2 and window.asset["revision"]==0
            assert not window.concept_accept.isEnabled()
            window.concept_select.setCurrentIndex(0)
            assert not window.canvas.ai_preview.isNull() and window.ai_proposal is None
            window.concept_text.setText("other");assert window.concept_select.count()==0 and not window.concept_accept.isEnabled()
            window.concept_text.setText("rectangle");window.concept_run.click();idle()
            window.concept_select.setCurrentIndex(1);window.concept_accept.click()
            assert not errors and window.asset["revision"]==1 and window.asset["status"]=="DRAFT"
            assert window.concept_select.count()==0
        finally:
            if window._job:
                window._job.control.cancel();window._job.wait(10000);app.processEvents()
            window.dirty=False;window.close()

def test_concept_pending_options_change_and_revert_discards_result(tmp_path,monkeypatch):
    """A reset of the pending request must survive reverting the text."""
    from PySide6.QtWidgets import QApplication
    from desktop.app import StudioWindow
    from desktop import concept_ui
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv("MLF_SAM3_DEV","1")
    monkeypatch.setattr(concept_ui,"config",lambda:{"expected_sha":SHA})
    png,masks=fixture();path=tmp_path/"source.png";path.write_bytes(png)
    with Studio(tmp_path/"concept-context") as studio:
        window=StudioWindow(studio)
        jobs=[];errors=[]
        monkeypatch.setattr(window,"show_error",lambda e:errors.append(str(e)))
        monkeypatch.setattr(window,"start_job",lambda label,operation,success,**kw:jobs.append(success))
        try:
            asset=studio.import_file(path);window.load_asset(asset["id"])
            window.show();app.processEvents()
            window.concept_text.setText("rectangle")
            concept_ui.run(window)
            assert len(jobs)==1 and window.concept_epoch==window._ai_epoch
            identity,_=studio.segmentation_input(asset["id"])
            prompt=ConceptPrompt(text="rectangle",threshold=window.concept_threshold.value())
            result=batch_from_masks(identity,window.category.currentData(),SAM3_MODEL,SHA,prompt,masks,np.array([.8,.9]))
            window.concept_text.setText("other")
            window.concept_text.setText("rectangle")
            assert window.concept_epoch is None
            jobs[0](result)
            assert window.concept_batch is None and not window.concept_accept.isEnabled()
            assert studio.get_asset(asset["id"])["revision"]==0 and not errors
            concept_ui.run(window)
            assert len(jobs)==2
            jobs[1](result)
            assert window.concept_batch==result and window.concept_select.count()==2
        finally:
            window.dirty=False;window.close();app.processEvents()
