import dataclasses
import pytest
from backend.studio.segmentation import ImageIdentity
from backend.studio.cv2d_video_preview import BoundFrame,compatible

def frame(i):
    return BoundFrame(ImageIdentity(str(i),"a"*64,0,96,64),"source",1,"b"*64,"video",
                      i,i*100,("plants","taxonomy",1,"c"*64))

def test_sequence_identity_and_order():
    a,b=frame(0),frame(1)
    compatible([a,b])
    for change in ({"source_id":"other"},{"source_version":2},{"source_sha":"d"*64},
                   {"video_id":"other"},{"taxonomy_key":("other","taxonomy",1,"c"*64)},
                   {"decoded_index":0},{"pts":0},{"identity":ImageIdentity("1","a"*64,0,97,64)}):
        with pytest.raises(ValueError):compatible([a,dataclasses.replace(b,**change)])
    with pytest.raises(ValueError):compatible([a,a])
    with pytest.raises(ValueError):compatible([b,a])


@pytest.mark.parametrize("origin",["LOCAL_VIDEO","SERVER_VIDEO"])
def test_registered_video_preview_and_explicit_cv2d_review(tmp_path,origin):
    """Actual imported video / SQLite / source replay / COCO; injected engine only."""
    import os,shutil
    import numpy as np
    from pycocotools import mask as cm
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from backend.studio.mock_intake import MockIntake
    from backend.studio.mock_video import demo_video
    from backend.studio.service import DesktopStudio
    from backend.studio.source_local_video import register
    from backend.studio.project_taxonomy import TaxonomyAuthority,TaxonomyCache
    from backend.studio.cv2d_video_preview import preview,read_frame,accept_frame,forward_ids
    from backend.studio.video_onnx_cpu import model_fingerprint
    from backend.studio.segmentation import Prompts
    from backend.studio.cv2d_task_policy import build_policy
    from backend.studio.cv2d_policy_authority import publish
    from backend.studio.cv2d_revision_draft import save_task_draft
    from backend.studio.training_class_mapping import digest
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.mock_review import MockReview
    from backend.studio.geometry import coco_stats
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        if os.environ.get("MLF_REQUIRE_FFMPEG")=="1":pytest.fail("Required FFmpeg missing")
        pytest.skip("FFmpeg not installed")
    authority=MockCatalog(tmp_path/"authority",mlh915=True)
    session=MockSession("annotator-a","plants")
    with DesktopStudio(workspace_for(authority.root,session)) as studio:
        intake=MockIntake(studio,session,authority)
        if origin=="LOCAL_VIDEO":
            path=tmp_path/"fixture.mp4";path.write_bytes(demo_video())
            frames=studio.import_video(path,1)
            source=register(studio,session,authority,frames[0]["id"],confirmed=True)
            authority.change_lease(session,source.task_id,0,"claim")
        else:
            source=authority.list_sources(session,media="VIDEO")[0]
            authority.change_lease(session,source.task_id,0,"claim")
            frames=intake.receive(source)
        assert len(frames)>=2
        frames=frames[:2];ids=[a["id"] for a in frames]
        d,t=TaxonomyAuthority(authority).current(session)
        cache=TaxonomyCache(studio,session,authority);cache.store(d,t)
        for identifier in ids:studio.bind_project_taxonomy(cache,d,identifier,["PL-LEAF"])
        before=[studio.get_asset(x) for x in ids]
        original=[studio.get_image(x) for x in ids]
        class Engine:
            fingerprint=model_fingerprint()
            def encode(self,identity,png):
                assert png in original
                return identity
            def step(self,identity,features,bank,index,frame_count,prompt):
                mask=np.zeros((identity.height,identity.width),np.uint8)
                mask[5:15,5+index:15+index]=1
                return mask,.9,1.
        seeds={"track1":("PL-DAMAGE",Prompts(((8.,8.,1),)))}
        assert forward_ids(studio,ids[0],2)==tuple(ids)
        results=preview(studio,session,authority,Engine(),ids,seeds)
        assert [studio.get_asset(x) for x in ids]==before
        assert len(results)==2 and results[0][0].source_sha==source.sha256
        assert results[0][0].pts<results[1][0].pts
        assert all(row[0].identity==row[1]["track1"].image for row in results)
        with pytest.raises(ValueError,match="VIDEO_SEQUENCE_ORDER"):
            preview(studio,session,authority,Engine(),ids[::-1],seeds)
        with pytest.raises(ValueError,match="VIDEO_CATEGORY_NOT_ASSIGNABLE"):
            preview(studio,session,authority,Engine(),ids,{"x":("unknown",Prompts(((8.,8.,1),)))})
        # Explicit simulated human selection uses existing AI acceptance/provenance,
        # never auto-accepts the AI preview or claims actual temporal inference.
        frame,proposals=results[1];prop=proposals["track1"]
        with pytest.raises(PermissionError,match="CONFIRMATION_REQUIRED"):
            accept_frame(studio,session,authority,frame,prop)
        draft=accept_frame(studio,session,authority,frame,prop,confirmed=True)
        assert studio.ai_provenance(draft["id"],draft["revision"])[0]["matchesAcceptedObject"]
        assert draft["status"]=="DRAFT" and draft["revision"]==frame.identity.revision+1
        with pytest.raises(ValueError,match="VIDEO_EMPTY_DRAFT_REQUIRED"):
            read_frame(studio,session,authority,frame.identity.asset_id)
        from backend.studio.project_taxonomy import parse_snapshot
        code=next(c["code"] for c in parse_snapshot(d,t)["categories"] if c["categoryId"]=="PL-DAMAGE")
        policy=build_policy(d,t,"INSTANCE_SEGMENTATION",domain="damage",selection_mode="EXACT",
                            category_code=code,guideline_version="1",guideline_text="Review each mask.")
        publish(authority,"taxonomy-admin-plants",policy)
        saved=save_task_draft(studio,session,authority,draft["id"],draft["revision"],
                             [(policy,digest(policy),{"objectCoverage":"COMPLETE","negativeConfirmed":False})])
        assert not saved["reviewVerified"] and not saved["trainingEligible"]
        out=MockOutbox(studio,session,authority);job=out.stage_cv2d(draft["id"],saved["asset"]["revision"])
        docs=out.preview(job["id"])["documents"]
        assert docs["metadata.json"]["source"]["sourceOrigin"]==origin
        ann=docs["instances.coco.json"]["annotations"]
        assert len(ann)==1
        expected=coco_stats(prop.object(),frame.identity.width,frame.identity.height)
        assert ann[0]["area"]==expected["area"] and ann[0]["bbox"]==expected["bbox"]
        encoded=ann[0]["segmentation"]
        if isinstance(encoded,list):encoded=cm.merge(cm.frPyObjects(encoded,frame.identity.height,frame.identity.width))
        assert np.array_equal(cm.decode(encoded),cm.decode(expected["rle"]))
        receipt=out.send(job["id"])
        assert receipt["reviewStatus"]=="PENDING_REVIEW"
        reviewer=MockReview(authority)
        reviewer.claim("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],cv2d=True)
        assert reviewer.decide("reviewer-plants",session.user_id,job["id"],receipt["receiptId"],
                               "APPROVED","",cv2d=True)["decision"]=="APPROVED"
        assert [studio.get_image(x) for x in ids]==original
