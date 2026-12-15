"""Actual Qt donor-style selection, immutable original and strict dimension qualification."""
import io
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialogButtonBox
from backend.studio.dimensionality import PROFILES
from backend.studio.preparation import Recipe
from backend.studio.service import DesktopStudio
from desktop.preparation_dialog import PreparationDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def source():
    y,x=np.indices((2300,2400),dtype=np.int32)
    rgb=np.stack((x%251,y%253,(x+y)%255),axis=-1).astype(np.uint8)
    out=io.BytesIO()
    Image.fromarray(rgb).save(out,format="PNG")
    return out.getvalue(),rgb


def point(canvas,x,y):
    r=canvas.image_rect()
    return QPoint(round(r.x()+x*r.width()/canvas.pix.width()),
                  round(r.y()+y*r.height()/canvas.pix.height()))


@pytest.mark.parametrize("profile",["256","384","512","640","768","1024","2048"])
def test_hover_click_fixed_crop(app,source,profile):
    png,rgb=source
    dialog=PreparationDialog(png,strict=True)
    try:
        dialog.resize(900,900);dialog.show();app.processEvents()
        dialog.output_profile.setCurrentText(profile)
        canvas=dialog.crop_canvas
        size=int(profile)
        committed=canvas.bounds
        pos=point(canvas,1700,1600)
        QTest.mouseMove(canvas,pos);app.processEvents()
        assert canvas.hover_bounds is not None and canvas.hover_bounds[2:]==(size,size)
        assert canvas.bounds==committed and dialog.recipe is None
        QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=pos);app.processEvents()
        assert dialog.recipe.crop==canvas.bounds and dialog.recipe.crop[2:]==(size,size)
        assert dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
        assert dialog.recipe.output is None and dialog.recipe.rotation==0
        before=dialog.preview_sha
        QTest.mouseMove(canvas,point(canvas,500,500));app.processEvents()
        assert dialog.preview_sha==before  # hover must not invalidate committed ROI
        from backend.studio.standardization import render_strict
        data,dimensions,meta=render_strict(png,dialog.recipe)
        assert dimensions==PROFILES[profile] and meta["outputSha256"]==before
        x,y,w,h=dialog.recipe.crop
        np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(data))),rgb[y:y+h,x:x+w])
    finally:dialog.close()


def test_custom_policy_and_small_source(app,source):
    png,_=source
    dialog=PreparationDialog(png,strict=True,target_sizes=[[512,512],[320,240]])
    try:
        assert dialog.output_profile.findText("640")==-1 and dialog.preset.findText("640")==-1
        dialog.output_profile.setCurrentText("Custom")
        dialog.w.setValue(320);dialog.h.setValue(240)
        dialog.resize(900,850);dialog.show();app.processEvents()
        QTest.mouseClick(dialog.crop_canvas,Qt.MouseButton.LeftButton,pos=point(dialog.crop_canvas,500,500))
        assert dialog.recipe.crop[2:]==(320,240)
        dialog.w.setValue(321);dialog.render_preview()
        assert dialog.recipe is None and "TARGET_SIZE_NOT_ALLOWED" in dialog.info.text()
    finally:dialog.close()
    out=io.BytesIO();Image.new("RGB",(200,200)).save(out,format="PNG")
    dialog=PreparationDialog(out.getvalue(),strict=True)
    try:
        dialog.output_profile.setCurrentText("512")
        dialog.render_preview()
        assert dialog.recipe is None
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    finally:dialog.close()


def test_multiple_independent_rois_and_sara(tmp_path,source):
    png,rgb=source
    path=tmp_path/"source.png";path.write_bytes(png)
    with DesktopStudio(tmp_path/"studio") as studio:
        original=studio.import_file(path)
        before=studio.get_image(original["id"])
        a=studio.prepare_image(original["id"],0,Recipe(crop=(300,300,256,256)))
        b=studio.prepare_image(original["id"],0,Recipe(crop=(600,600,512,512)))
        assert a["id"]!=b["id"] and a["parentId"]==b["parentId"]==original["id"]
        assert a["groupId"]==b["groupId"]==original["groupId"]
        assert not a["objects"] and not b["objects"]
        draft=studio.save(a["id"],0,[{"id":"a","categoryId":"class-1","points":[[70,80],[115,80],[115,130],[70,130]]}])
        approved=studio.approve_mock(a["id"],draft["revision"])
        plan=studio.inspect_rotation_profile(a["id"],approved["revision"],"LIGHT")
        assert plan["report"]["admitted"]==3
        children=studio.augment_rotation_profile(a["id"],approved["revision"],"LIGHT",confirmation_token=plan["confirmationToken"])
        assert len(children)==3 and all((c["width"],c["height"],c["status"])==(256,256,"DRAFT") for c in children)
        assert studio.get_image(original["id"])==before


@pytest.mark.parametrize("size",[256,384,512,640,768,1024,2048])
def test_roi_pixel_coordinate_contract(app,tmp_path,source,size):
    """Independent absolute-coordinate oracle across crop, canvas, DB and COCO."""
    import json,zipfile
    from PySide6.QtCore import QPointF
    from pycocotools.coco import COCO
    from pycocotools import mask as cm
    from backend.studio.geometry import validate_objects,coco_stats,GeometryError
    from desktop.app import Canvas
    png,rgb=source
    path=tmp_path/"source.png";path.write_bytes(png)
    x0,y0=101,73
    # Asymmetric integer rectangle in the ROI, not in original-photo space.
    x1,y1,x2,y2=size//8,size//4,size//2,3*size//8
    points=[[x1,y1],[x2,y1],[x2,y2],[x1,y2]]
    with DesktopStudio(tmp_path/"coordinate-studio") as studio:
        root=studio.import_file(path)
        base=studio.prepare_image(root["id"],0,Recipe(crop=(x0,y0,size,size)))
        data=studio.get_image(base["id"])
        np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(data))),rgb[y0:y0+size,x0:x0+size])
        canvas=Canvas()
        try:
            canvas.set_asset(data,[])
            for w,h,zoom,pan in [(700,520,1.,(0,0)),(1000,680,2.5,(31,-47)),(520,480,.6,(-19,23))]:
                canvas.resize(w,h);canvas.zoom=zoom;canvas.pan=QPointF(*pan)
                for p in points+[[0,0],[size,size],[size/3+.125,size/5+.375]]:
                    np.testing.assert_allclose(canvas.canonical_point(canvas.map_point(p)),p,rtol=0,atol=1e-9)
            # Fractional geometry remains floating point; bounds are image edges.
            obj={"id":"p","categoryId":"class-1","points":points}
            bad=dict(obj,points=[[x1,y1],[size+.01,y1],[x2,y2]])
            with pytest.raises(GeometryError):validate_objects([bad],size,size)
            draft=studio.save(base["id"],0,[obj])
            assert studio.get_asset(base["id"])["objects"][0]["points"]==points
            approved=studio.approve_mock(base["id"],draft["revision"])
            child=studio.augment_parameterized(base["id"],approved["revision"],"ROTATE_AFFINE",
                                               {"degrees":90,"photometric":[]})
            assert (child["width"],child["height"])==(size,size)
            expected=[[y,size-x] for x,y in points]
            np.testing.assert_allclose(child["objects"][0]["points"],expected,rtol=0,atol=1e-9)
            mask=np.zeros((size,size),dtype=np.uint8);mask[y1:y2,x1:x2]=1
            np.testing.assert_array_equal(cm.decode(coco_stats(approved["objects"][0],size,size)["rle"]),mask)
            np.testing.assert_array_equal(cm.decode(coco_stats(child["objects"][0],size,size)["rle"]),np.rot90(mask))
            studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
            with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as archive:
                api=COCO();api.dataset=json.loads(archive.read("instances.json"));api.createIndex()
                for asset,expected_mask in [(base,mask),(child,np.rot90(mask))]:
                    row=next(i for i in api.imgs.values() if i["file_name"]=="images/"+asset["id"]+".png")
                    assert (row["width"],row["height"])==(size,size)
                    ann,=api.loadAnns(api.getAnnIds(imgIds=[row["id"]]))
                    np.testing.assert_array_equal(api.annToMask(ann),expected_mask)
                    assert ann["area"]==int(expected_mask.sum())
                    xx,yy,ww,hh=ann["bbox"]
                    assert 0<=xx<=xx+ww<=size and 0<=yy<=yy+hh<=size
        finally:canvas.close()
