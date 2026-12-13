"""Adapter regression fixtures only; no actual PSNC qualification."""
import io
import zipfile
import numpy as np
import pytest
from PIL import Image

pytest.importorskip("cv2")
from scripts.prepare_psnc_reference import binary_mask, pair, inventory


def encoded(im,fmt="PNG",**kwargs):
    b=io.BytesIO()
    im.save(b,format=fmt,**kwargs)
    return b.getvalue()


@pytest.mark.parametrize("level",[1,127,255])
def test_exact_scalar(level):
    a=np.zeros((64,96),dtype=np.uint8);a[15:40,20:45]=level
    with Image.open(io.BytesIO(encoded(Image.fromarray(a)))) as im:
        actual,encoding=binary_mask(im)
    assert np.array_equal(actual,a>0)


@pytest.mark.parametrize("mode",["RGB","RGBA"])
def test_exact_colour_or_alpha(mode):
    a=np.zeros((64,96,len(mode)),dtype=np.uint8)
    a[15:40,20:45]=[255,0,0] if mode=="RGB" else [255,0,0,255]
    with Image.open(io.BytesIO(encoded(Image.fromarray(a)))) as im:
        mask,encoding=binary_mask(im)
    assert mask.sum()==625


def test_multilevel_rejected():
    a=np.zeros((64,96),dtype=np.uint8);a[10:20]=1;a[20:30]=255
    with Image.open(io.BytesIO(encoded(Image.fromarray(a)))) as im:
        with pytest.raises(ValueError,match="two-level"):
            binary_mask(im)


@pytest.mark.parametrize("orientation",[1,6])
def test_pair_alignment(orientation):
    a=np.zeros((64,96),dtype=np.uint8);a[15:40,20:45]=255
    image=Image.new("RGB",(96,64),"green")
    exif=image.getexif();exif[274]=orientation
    png,mask,area,points,encoding,policy=pair(encoded(image,"JPEG",exif=exif),encoded(Image.fromarray(a)))
    with Image.open(io.BytesIO(mask)) as im:
        actual=np.asarray(im)
    expected=a if orientation==1 else np.rot90(a,-1)
    assert np.array_equal(actual,expected)
    assert len(points)==6 and all(actual[y,x]==label*255 for x,y,label in points)


def test_ambiguous_orientation_rejected():
    image=Image.new("RGB",(96,96),"green")
    exif=image.getexif();exif[274]=6
    a=np.zeros((96,96),dtype=np.uint8);a[15:40,20:45]=255
    with pytest.raises(ValueError,match="Ambiguous"):
        pair(encoded(image,"JPEG",exif=exif),encoded(Image.fromarray(a)))


def test_inventory_scoped_and_ambiguous():
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        for path in ["dataset/beet/Disease_Segmentation/Images/SICK_1.JPG",
                     "dataset/beet/disease_segmentation/masks/sick_1.png",
                     "dataset/rye/disease_segmentation/images/sick_1.jpg",
                     "dataset/rye/disease_segmentation/images/sick_1.PNG",
                     "dataset/rye/disease_segmentation/masks/sick_1.png",
                     "dataset/rye/leaves_segmentation/images/sick_2.jpg"]:
            z.writestr(path,b"x")
    diagnostic={}
    with zipfile.ZipFile(b) as z:
        _,pairs=inventory(z,diagnostic)
    assert len(pairs)==1 and "beet" in pairs[0][0] and "beet" in pairs[0][1]
    assert diagnostic["matchedPairs"]==1 and len(diagnostic["ambiguousKeys"])==1
    assert len(diagnostic["inventory"])==6


def test_failed_selection_preserves_diagnostics(tmp_path,monkeypatch):
    import hashlib
    import json
    import sys
    from scripts import prepare_psnc_reference as adapter
    archive=tmp_path/"fixture.zip"
    with zipfile.ZipFile(archive,"w") as z:
        z.writestr("beet/disease_segmentation/images/sick_1.jpg",b"invalid jpeg")
        z.writestr("beet/disease_segmentation/masks/sick_1.png",b"invalid png")
    monkeypatch.setattr(adapter,"MD5",hashlib.md5(archive.read_bytes()).hexdigest())
    output=tmp_path/"out"
    monkeypatch.setattr(sys,"argv",["prepare",str(archive),str(output)])
    with pytest.raises(ValueError,match="Fewer than 50"):
        adapter.main()
    report=json.loads((output/"selection.json").read_text())
    assert report["status"]=="FAIL" and report["selected"]==0
    assert report["matchedPairs"]==1 and report["eligible"]==0
    assert len(report["inventory"])==2 and len(report["rejected"])==1
    assert sum(report["rejectionCounts"].values())==1
    assert not (output/"manifest.json").exists()


def test_multiframe_png_rejected():
    a=np.zeros((64,96),dtype=np.uint8);a[15:40,20:45]=255
    first=Image.fromarray(a)
    second=Image.fromarray(np.roll(a,4,axis=0))
    apng=encoded(first,save_all=True,append_images=[second],duration=100,loop=0)
    with pytest.raises(ValueError,match="Unsupported image format"):
        pair(apng,encoded(first))
    with Image.open(io.BytesIO(apng)) as im:
        with pytest.raises(ValueError,match="single PNG"):
            binary_mask(im)
