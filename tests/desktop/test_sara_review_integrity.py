import numpy as np
import pytest
from backend.studio.service import DesktopStudio
from backend.studio.sara_review import new_area,edit_report,validate_evidence,read
from backend.studio.sara import matrices
from backend.studio.db import transaction
from test_sara_contract import fixture

@pytest.mark.parametrize("angle",[10,20,90,180,270])
def test_new_area_exact_pixel_center_oracle(angle):
    w,h=64,48
    ctx={"roi":[100,100,w,h],"targetSize":[w,h],"sourceSize":[300,300]}
    _,inv,_,_,_=matrices(ctx,angle)
    y,x=np.indices((h,w),dtype=float)
    bx=inv[0]*(x+.5)+inv[1]*(y+.5)+inv[2]
    by=inv[3]*(x+.5)+inv[4]*(y+.5)+inv[5]
    expected=(bx<0)|(bx>=w)|(by<0)|(by>=h)
    actual=new_area({"sourceAware":ctx,"parameters":{"degrees":angle}})
    np.testing.assert_array_equal(actual,expected)
    assert bool(actual.any())==(angle!=180)

def test_significant_edit_reason_required_revision_bound(tmp_path):
    import cv2
    with DesktopStudio(tmp_path/"work") as s:
        _,base=fixture(s,tmp_path)
        c=s.augment_parameterized(base["id"],base["revision"],"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        # Same identity and category, but a wholly different location.
        d=s.save(c["id"],c["revision"],[{"id":"p","categoryId":"class-1","points":[[5,5],[15,5],[15,15],[5,15]]}])
        mask,report=s.sara_review_info(d["id"],d["revision"])
        assert mask.any() and report["changes"][0]["maskIoU"]==0
        with pytest.raises(ValueError,match="SARA_EDIT_REVIEW_REQUIRED"):
            s.approve_mock(d["id"],d["revision"],coverage_confirmed=True)
        assert s.get_asset(d["id"])["revision"]==d["revision"]
        approved=s.approve_mock(d["id"],d["revision"],coverage_confirmed=True,edit_reason="Reviewed contour correction")
        with transaction(s.db_path) as db:
            evidence=read(db,d["id"],approved["revision"])
            assert evidence["report"]==report
            assert evidence["reason"]=="Reviewed contour correction"
        assert s.export_bytes()
        validate_evidence(report,evidence)
        with pytest.raises(ValueError,match="SARA_EDIT_REVIEW_MISMATCH"):
            validate_evidence(report,{"report":{"policy":"fake","changes":[]},"reason":"fake"})

def test_inherited_attribute_change_requires_review():
    obj={"id":"a","categoryId":"class-1","points":[[2,2],[8,2],[8,8],[2,8]]}
    before={"instances":{"a":{"disease":"A"}}};after={"instances":{"a":{"disease":"B"}}}
    r=edit_report([obj],[obj],16,16,before,after)
    assert r["changes"]==[{"instanceId":"a","maskIoU":1.0,"areaRatio":1.0,"changedInheritedAttributes":["disease"]}]
    with pytest.raises(ValueError,match="SARA_EDIT_REVIEW_REQUIRED"):
        validate_evidence(r,None)
