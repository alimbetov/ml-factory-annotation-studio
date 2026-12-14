"""Material firewall: advisory visibility, full preflight and final replay."""
import io
import numpy as np
import pytest
from PIL import Image
from backend.studio.service import Studio,ConflictError
from backend.studio.geometry import mask_from_array
from backend.studio.material_visibility import inspect_visibility
from backend.studio.db import transaction

def image(a):
    f=io.BytesIO();Image.fromarray(a).save(f,format="PNG");return f.getvalue()

def test_visibility_advisory_detects_erased_contrast():
    a=np.zeros((32,40,3),np.uint8)+40
    a[8:24,10:30]=180
    b=np.zeros_like(a)+40
    o=[{"id":"p","categoryId":"class-1","points":[[10,8],[30,8],[30,24],[10,24]]}]
    report=inspect_visibility(image(a),image(b),o,40,32)
    assert report["status"]=="REVIEW_REQUIRED" and "p:LOCAL_CONTRAST_LOSS" in report["warnings"]
    assert inspect_visibility(image(a),image(a),o,40,32)["status"]=="NO_WARNING"

def root(studio,tmp_path,tiny=False,polygon=False):
    a=np.zeros((96,128,3),np.uint8)+40;a[12:42,16:48]=180
    m=np.zeros((96,128),np.uint8);m[12:42,16:48]=1
    if tiny:m[2,2]=1
    p=tmp_path/"source.png";p.write_bytes(image(a))
    x=studio.import_file(p)
    obj={"id":"p","categoryId":"class-1","points":[[16,12],[48,12],[48,42],[16,42]]} if polygon else {"id":"p","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(m,128,96)}
    d=studio.save(x["id"],0,[obj])
    return studio.approve_mock(x["id"],d["revision"])

def test_preflight_no_writes_and_exact_confirmation(tmp_path):
    pytest.importorskip("cv2")
    with Studio(tmp_path/"work") as s:
        a=root(s,tmp_path);k=a["id"];v=a["revision"]
        s.augment(k,v,"ROTATE_180")
        before={x["id"] for x in s.list_assets()}
        report=s.inspect_rotation_profile(k,v,"LIGHT",legacy_expanded=True)
        assert report["report"]["admitted"]==2 and report["report"]["duplicates"]==1
        assert {x["id"] for x in s.list_assets()}==before
        s.augment(k,v,"ROTATE_90_CW")
        with pytest.raises(ConflictError):s.augment_rotation_profile(k,v,"LIGHT",legacy_expanded=True,confirmation_token=report["confirmationToken"])
        fresh=s.inspect_rotation_profile(k,v,"LIGHT",legacy_expanded=True)
        assert fresh["report"]["admitted"]==1
        assert len(s.augment_rotation_profile(k,v,"LIGHT",legacy_expanded=True,confirmation_token=fresh["confirmationToken"]))==1

def test_unsafe_filtered_only_after_confirmation(tmp_path,monkeypatch):
    pytest.importorskip("cv2")
    import backend.studio.service as module
    from backend.studio.rotation_augmentation import UnsafeRotation
    actual=module.apply
    def guarded(png,objects,op,params,labels):
        if params["degrees"]==180:raise UnsafeRotation("Injected clipping risk")
        return actual(png,objects,op,params,labels)
    monkeypatch.setattr(module,"apply",guarded)
    with Studio(tmp_path/"work") as s:
        a=root(s,tmp_path);k=a["id"];v=a["revision"]
        p=s.inspect_rotation_profile(k,v,"LIGHT",legacy_expanded=True)
        assert p["report"]["unsafe"]==1 and p["report"]["admitted"]==2
        result=s.augment_rotation_profile(k,v,"LIGHT",legacy_expanded=True,confirmation_token=p["confirmationToken"])
        assert len(result)==2

def test_replay_blocks_tampered_recipe_and_allows_human_edit(tmp_path):
    with Studio(tmp_path/"work") as s:
        a=root(s,tmp_path,polygon=True);k=a["id"];v=a["revision"]
        c=s.augment_parameterized(k,v,"BRIGHTNESS",{"factor":1.1})
        # An intentional human edit is a new revision, not an altered generation record.
        d=s.save(c["id"],c["revision"],[{"id":"p","categoryId":"class-1","points":[[17,13],[47,13],[47,41],[17,41]]}])
        s.approve_mock(c["id"],d["revision"])
        assert s.export_bytes()
        with transaction(s.db_path,write=True) as db:
            import json
            raw=db.execute("SELECT recipe_json FROM augmentation_recipes WHERE asset_id=?",(c["id"],)).fetchone()[0]
            recipe=json.loads(raw);recipe["parameters"]["factor"]=.9
            db.execute("UPDATE augmentation_recipes SET recipe_json=? WHERE asset_id=?",(json.dumps(recipe),c["id"]))
        with pytest.raises(ValueError,match="replay"):s.export_bytes()

def test_orthogonal_replay_detects_initial_revision_corruption(tmp_path):
    with Studio(tmp_path/"work") as s:
        a=root(s,tmp_path);c=s.augment(a["id"],a["revision"],"HFLIP")
        s.approve_mock(c["id"],c["revision"])
        assert s.export_bytes()
        with transaction(s.db_path,write=True) as db:
            db.execute("UPDATE annotation_revisions SET objects_json='[]' WHERE asset_id=? AND revision=1",(c["id"],))
        with pytest.raises(ValueError,match="replay"):s.export_bytes()
