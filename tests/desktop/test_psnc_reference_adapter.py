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
    with pytest.raises(ValueError,match="Insufficient eligible LESION"):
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


def test_public_boundary_recovery_is_opt_in():
    a=np.zeros((160,160),dtype=np.uint8)
    a[20:140,20:140]=255
    a[20,20:140]=127
    a[19,20:140]=20
    with Image.open(io.BytesIO(encoded(Image.fromarray(a)))) as im:
        with pytest.raises(ValueError,match="two-level"):
            binary_mask(im)
        mask,encoding=binary_mask(im,allow_public_boundary=True)
    assert encoding=="psnc-derived-L128-IoU95-contour"
    assert np.array_equal(mask,a>=128)


@pytest.mark.parametrize("kind",["large_middle_region","remote_middle_island","no_white_endpoint"])
def test_public_boundary_rejects_unstable_or_noncontour(kind):
    a=np.zeros((160,160),dtype=np.uint8);a[20:140,20:140]=255
    if kind=="large_middle_region":
        a[40:110,40:110]=127
    elif kind=="remote_middle_island":
        a[5:7,5:7]=127
    else:
        a[20:140,20:140]=200
        a[20,20:140]=127
    # Interior island far from an actual contour must be uncertain below threshold.
    with Image.open(io.BytesIO(encoded(Image.fromarray(a)))) as im:
        with pytest.raises(ValueError):
            binary_mask(im,allow_public_boundary=True)


def test_actual_histogram_evidence():
    from scripts.prepare_psnc_reference import grayscale_evidence
    a=np.array([[0,0,32],[127,224,255]],dtype=np.uint8)
    with Image.open(io.BytesIO(encoded(Image.fromarray(a)))) as im:
        e=grayscale_evidence(im)
    assert e["histogram"]=={"0":2,"32":1,"127":1,"224":1,"255":1}
    assert e["levelCount"]==5 and e["thresholdIoU"]==.5


def test_mixed_selection_preserves_fixed_cohorts():
    from collections import Counter
    from scripts.prepare_psnc_reference import select_mixed
    candidates=[(i/1000,f"beet/{kind}/images/{i}.jpg")
                for kind,n in (("disease_segmentation",34),("leaves_segmentation",18))
                for i in range(n)]
    result=select_mixed(candidates)
    assert len(result)==50 and len({c[0][1] for c in result})==50
    assert Counter(t for c,g,t in result)=={"LESION":32,"LEAF":18}
    counts=Counter((g,t) for c,g,t in result)
    from scripts.qualify_ai_reference import PUBLIC_GROUPS, PUBLIC_STRATA
    assert counts=={(g,t):n for t,ns in PUBLIC_STRATA.items() for g,n in zip(PUBLIC_GROUPS,ns)}
    assert all(sum(g==group for c,g,t in result)==10 for group in PUBLIC_GROUPS)
    assert result==select_mixed(list(reversed(candidates)))
    assert sum(t=="LEAF" for c,g,t in result)==18
    with pytest.raises(ValueError,match="Insufficient eligible LESION"):
        select_mixed([c for c in candidates if "leaves_segmentation" in c[1]])
    with pytest.raises(ValueError,match="Insufficient eligible LEAF"):
        select_mixed([c for c in candidates if "disease_segmentation" in c[1]])


def test_inventory_separates_targets():
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        for kind in ("disease_segmentation","leaves_segmentation"):
            for directory,extension in (("images","jpg"),("masks","png")):
                z.writestr(f"dataset/beet/{kind}/{directory}/same.{extension}",b"x")
    with zipfile.ZipFile(b) as z:
        diag={}
        _,pairs=inventory(z,diag)
    assert len(pairs)==2 and diag["matchedByTarget"]=={"LESION":1,"LEAF":1}
    assert all(i.split("/")[2]==m.split("/")[2] for i,m in pairs)


def test_v3_archive_to_manifest_and_preflight(tmp_path,monkeypatch):
    import hashlib
    import json
    import sys
    from scripts import prepare_psnc_reference as adapter
    from scripts.qualify_ai_reference import load_manifest,reference,checked_path
    from backend.studio.service import Studio
    archive=tmp_path/"synthetic-contract.zip"
    with zipfile.ZipFile(archive,"w") as z:
        idx=0
        for kind,count in (("disease_segmentation",34),("leaves_segmentation",18)):
            for i in range(count):
                idx+=1
                image=Image.new("RGB",(96,64),(idx,80,120))
                a=np.zeros((64,96),dtype=np.uint8);a[10:30+i%10,20:45]=255
                prefix=f"dataset/beet/{kind}"
                z.writestr(f"{prefix}/images/{i}.png",encoded(image))
                z.writestr(f"{prefix}/masks/{i}.png",encoded(Image.fromarray(a)))
    monkeypatch.setattr(adapter,"MD5",hashlib.md5(archive.read_bytes()).hexdigest())
    out=tmp_path/"public"
    monkeypatch.setattr(sys,"argv",["prepare",str(archive),str(out)])
    adapter.main()
    rows,digest=load_manifest(out,public_reference=True)
    assert len(rows)==50 and len(digest)==64
    report=json.loads((out/"selection.json").read_text())
    assert report["eligible"]==52 and report["selectedByTarget"]=={"LESION":32,"LEAF":18}
    for row in rows:
        path,_=checked_path(out/"images",row,"image","imageSha256")
        with Studio(tmp_path/row["id"]) as studio:
            asset=studio.import_file(path)
            identity,png=studio.segmentation_input(asset["id"])
            assert identity.sha256==row["canonicalSha256"]
            gt,points=reference(out,row,identity)
            assert len(points)==6 and gt.any()
    m=json.loads((out/"manifest.json").read_text())
    m["cohorts"]={"LESION":30,"LEAF":20}
    (out/"manifest.json").write_text(json.dumps(m),encoding="utf-8")
    with pytest.raises(ValueError,match="Public cohort contract"):
        load_manifest(out,public_reference=True)
