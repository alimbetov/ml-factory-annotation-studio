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


@pytest.mark.parametrize("profile",["256","512","640","1024","2048"])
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
