"""SARA A–D, output coordinate contract and independent COCO consumer."""
import io,json,math,zipfile
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as cm
from pycocotools.coco import COCO
from backend.studio.service import Studio
from backend.studio.preparation import Recipe
from backend.studio.geometry import coco_stats
from backend.studio.rotation_augmentation import UnsafeRotation
pytest.importorskip("cv2")

def fixture(studio,tmp_path,xy=(224,224),edge=False):
    y,x=np.indices((960,960))
    rgb=np.stack((40+x%181,50+y%171,60+(x+y)%161),axis=-1).astype(np.uint8)
    path=tmp_path/"source.png";Image.fromarray(rgb).save(path)
    root=studio.import_file(path)
    a=studio.prepare_image(root["id"],0,Recipe(crop=(*xy,512,512)))
    points=[[12,12],[58,12],[58,58],[12,58]] if edge else [[150,180],[220,180],[220,250],[150,250]]
    d=studio.save(a["id"],0,[{"id":"p","categoryId":"class-1","points":points}])
    a=studio.approve_mock(a["id"],d["revision"])
    return root,a,rgb

def test_A_B_output_coordinates_and_independent_coco(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root,a,rgb=fixture(studio,tmp_path)
        k,v=a["id"],a["revision"]
        np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(studio.get_image(k)))),rgb[224:736,224:736])
        c=studio.augment_parameterized(k,v,"ROTATE_AFFINE",{"degrees":10,"photometric":[]})
        assert (c["width"],c["height"])==(512,512) and c["status"]=="DRAFT"
        pix=np.asarray(Image.open(io.BytesIO(studio.get_image(c["id"]))))
        assert pix.min()>0
        t=math.radians(10);co,si=math.cos(t),math.sin(t)
        expected=Image.fromarray(rgb).transform((512,512),Image.Transform.AFFINE,
            (co,-si,480-co*256+si*256,si,co,480-si*256-co*256),resample=Image.Resampling.BICUBIC)
        np.testing.assert_array_equal(pix,np.asarray(expected))
        p=np.array(a["objects"][0]["points"])-256
        wanted=np.stack((co*p[:,0]+si*p[:,1]+256,-si*p[:,0]+co*p[:,1]+256),axis=1)
        np.testing.assert_allclose(c["objects"][0]["points"],wanted,atol=1e-9)
        assert ((wanted>=0)&(wanted<=512)).all()
        mask=cm.decode(coco_stats(a["objects"][0],512,512)["rle"])
        yy,xx=np.indices((512,512),dtype=np.float64)
        ax=np.floor(co*(xx+.5-256)-si*(yy+.5-256)+256).astype(int)
        by=np.floor(si*(xx+.5-256)+co*(yy+.5-256)+256).astype(int)
        valid=(ax>=0)&(ax<512)&(by>=0)&(by<512)
        oracle=np.zeros_like(mask);oracle[valid]=mask[by[valid],ax[valid]]
        with pytest.raises(ValueError,match="SARA_COVERAGE_REVIEW_REQUIRED"):studio.approve_mock(c["id"],c["revision"])
        studio.approve_mock(c["id"],c["revision"],coverage_confirmed=True)
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            api=COCO();api.dataset=json.loads(z.read("instances.json"));api.createIndex()
            row=next(i for i in api.imgs.values() if i["file_name"]=="images/"+c["id"]+".png")
            assert (row["width"],row["height"])==(512,512)
            ann=api.loadAnns(api.getAnnIds(imgIds=[row["id"]]))[0]
            np.testing.assert_array_equal(api.annToMask(ann),oracle)
            assert ann["area"]==int(oracle.sum())
            x,y,w,h=ann["bbox"];assert 0<=x<=x+w<=512 and 0<=y<=y+h<=512
            meta=json.loads(z.read("provenance/"+c["id"]+".json"))["augmentation"]
            assert meta["annotationCoordinateSpace"]=="OUTPUT_PIXEL_EDGES"
            assert meta["sourceAware"]["roi"]==[224,224,512,512]

@pytest.mark.parametrize("xy,edge,code",[((224,224),True,"SARA_OBJECT_CLIPPING"),((0,0),False,"SARA_SOURCE_OUT_OF_BOUNDS")])
def test_C_D_reject_before_persistence(tmp_path,xy,edge,code):
    with Studio(tmp_path/"work") as studio:
        _,a,_=fixture(studio,tmp_path,xy,edge)
        before={a["id"] for a in studio.list_assets()}
        with pytest.raises(UnsafeRotation,match=code):
            studio.augment_parameterized(a["id"],a["revision"],"ROTATE_AFFINE",{"degrees":20,"photometric":[]})
        assert {a["id"] for a in studio.list_assets()}==before

def test_profile_read_only_fixed_canvas_and_confirmation(tmp_path):
    with Studio(tmp_path/"work") as studio:
        root,a,_=fixture(studio,tmp_path)
        before={a["id"] for a in studio.list_assets()}
        p=studio.inspect_rotation_profile(a["id"],a["revision"],"LIGHT")
        assert p["plan"]["mode"]=="SARA" and p["report"]["admitted"]==3
        assert {a["id"] for a in studio.list_assets()}==before
        result=studio.augment_rotation_profile(a["id"],a["revision"],"LIGHT",confirmation_token=p["confirmationToken"])
        assert len(result)==3 and all((a["width"],a["height"])==(512,512) for a in result)
        from PySide6.QtWidgets import QApplication
        from desktop.rotation_preview_dialog import RotationPreviewDialog
        app=QApplication.instance() or QApplication([])
        sample=p["sample"];sample.update(plan=p["plan"],report=p["report"])
        dialog=RotationPreviewDialog(sample);dialog.show();app.processEvents()
        assert all(not v.pixmap().isNull() for v in dialog.views)
        dialog.reject()
