import io,json,zipfile
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as cm
from backend.studio.geometry import mask_from_array,coco_stats
from backend.studio.augmentation import apply
from backend.studio.service import Studio

def sample():
    s=io.BytesIO();Image.new("RGB",(24,24),(100,120,140)).save(s,format="PNG")
    m=np.zeros((24,24),dtype=np.uint8);m[4:18,4:18]=1;m[8:12,8:12]=0
    return s.getvalue(),m,[{"id":"p","categoryId":"class-1","geometryType":"MASK","maskRle":mask_from_array(m,24,24)}]

@pytest.mark.parametrize("operation,params",[("BRIGHTNESS",{"factor":1.2}),("CONTRAST",{"factor":1.2}),("GAMMA",{"factor":1.2}),
("SATURATION",{"factor":1.2}),("GAUSSIAN_BLUR",{"factor":1}),("GAUSSIAN_NOISE",{"sigma":3,"seed":7})])
def test_photometric_geometry(operation,params):
    png,m,objects=sample()
    output,changed,w,h,_=apply(png,objects,operation,params)
    assert (w,h)==(24,24) and changed==objects
    assert apply(png,objects,operation,params)[0]==output

def test_resize_and_crop():
    png,m,objects=sample()
    _,changed,w,h,_=apply(png,objects,"RESIZE",{"width":48,"height":48})
    assert np.array_equal(cm.decode(coco_stats(changed[0],w,h)["rle"]),np.repeat(np.repeat(m,2,0),2,1))
    with pytest.raises(ValueError): apply(png,objects,"RESIZE",{"width":3,"height":3})
    _,changed,w,h,_=apply(png,objects,"CROP",{"x":0,"y":0,"width":12,"height":24,"minVisibleFraction":.3})
    assert np.array_equal(cm.decode(coco_stats(changed[0],w,h)["rle"]),m[:,:12])
    with pytest.raises(ValueError): apply(png,objects,"CROP",{"x":0,"y":0,"width":12,"height":24,"minVisibleFraction":.9})

def test_service_recipe_export(tmp_path):
    png,_,objects=sample()
    path=tmp_path/"img.png";path.write_bytes(png)
    with Studio(tmp_path/"work") as studio:
        a=studio.import_file(path);d=studio.save(a["id"],0,objects);a=studio.approve_mock(a["id"],d["revision"])
        child=studio.augment_parameterized(a["id"],a["revision"],"GAUSSIAN_NOISE",{"sigma":3,"seed":1})
        studio.approve_mock(child["id"],child["revision"])
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            p=json.loads(z.read(f"provenance/{child['id']}.json"))
            assert p["augmentation"]["parameters"]["seed"]==1
