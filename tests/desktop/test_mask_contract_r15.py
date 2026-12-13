"""Model-neutral mask contract: exact raster topology and persistence."""
import io
import json
import zipfile
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as cm
from backend.studio.geometry import GeometryError, mask_from_array, coco_stats, validate_objects, transform_objects, OPERATIONS
from backend.studio.service import Studio


def example():
    mask = np.zeros((24,32), dtype=np.uint8)
    mask[2:14,2:14] = 1
    mask[5:10,5:10] = 0
    mask[18:22,20:25] = 1
    return mask


def test_mask_topology_persistence_export(tmp_path):
    mask = example()
    obj = {"id":"m","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(mask,32,24)}
    path=tmp_path/"source.png"
    Image.new("RGB",(32,24)).save(path)
    with Studio(tmp_path/"work") as studio:
        asset=studio.import_file(path)
        draft=studio.save(asset["id"],0,[obj])
        approved=studio.approve_mock(asset["id"],draft["revision"])
        for op in OPERATIONS:
            result,w,h=transform_objects([obj],32,24,op)
            expected={"HFLIP":np.fliplr,"VFLIP":np.flipud,"ROTATE_90_CW":lambda x:np.rot90(x,-1),
                      "ROTATE_180":lambda x:np.rot90(x,2),"ROTATE_270_CW":lambda x:np.rot90(x,1)}[op](mask)
            assert np.array_equal(cm.decode(coco_stats(result[0],w,h)["rle"]),expected)
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            annotation=json.loads(z.read("instances.json"))["annotations"][0]
            rle=annotation["segmentation"]
            rle["counts"]=rle["counts"].encode("ascii")
            assert np.array_equal(cm.decode(rle),mask)
            assert annotation["area"] == int(mask.sum())
    with Studio(tmp_path/"work") as studio:
        assert studio.get_asset(asset["id"])["objects"] == [obj]


def test_mask_rejects_bad_shape_empty_and_malformed_runs():
    with pytest.raises(GeometryError):
        mask_from_array(np.ones((24,31),dtype=np.uint8),32,24)
    with pytest.raises(GeometryError):
        mask_from_array(np.zeros((24,32),dtype=np.uint8),32,24)
    with pytest.raises(GeometryError):
        mask_from_array(np.ones((24,32),dtype=float),32,24)
    for counts in ["1","z","0","é","P"]:
        with pytest.raises(GeometryError):
            validate_objects([{"id":"m","categoryId":"class-1","geometryType":"MASK",
                               "maskRle":{"size":[24,32],"counts":counts}}],32,24)
