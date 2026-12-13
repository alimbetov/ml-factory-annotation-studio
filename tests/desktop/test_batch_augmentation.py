import numpy as np
import pytest
from pycocotools import mask as cm
from backend.studio.service import Studio
from backend.studio.geometry import OPERATIONS,coco_stats

def test_batch_atomicity_and_geometry(tmp_path):
    with Studio(tmp_path/"work") as studio:
        src=studio.save("demo-image",0,[{"id":"a","categoryId":"class-1","points":[[10,10],[40,10],[35,40]]}])
        approved=studio.approve_mock(src["id"],src["revision"])
        original=studio.get_image(src["id"])
        def fail(): raise RuntimeError("cancel")
        with pytest.raises(RuntimeError):
            studio.augment_batch(src["id"],approved["revision"],list(OPERATIONS),before_commit=fail)
        assert len(studio.list_assets())==1
        children=studio.augment_batch(src["id"],approved["revision"],list(OPERATIONS))
        assert len(children)==5 and len(studio.list_assets())==6
        mask=cm.decode(coco_stats(approved["objects"][0],approved["width"],approved["height"])["rle"])
        expected=[np.fliplr(mask),np.flipud(mask),np.rot90(mask,-1),np.rot90(mask,2),np.rot90(mask,1)]
        for child,target in zip(children,expected):
            actual=cm.decode(coco_stats(child["objects"][0],child["width"],child["height"])["rle"])
            assert np.array_equal(actual,target)
            assert child["status"]=="DRAFT" and child["groupId"]==src["groupId"]
        assert studio.get_image(src["id"])==original
