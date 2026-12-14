import copy
import pytest
from scripts.prepare_coco_photo_reference import select,CATEGORIES,BANDS
from scripts.qualify_coco_photo_reference import gate,metrics

def inventory():
    images=[];anns=[];cats=[{"id":i+1,"name":c} for i,c in enumerate(CATEGORIES)]
    for c in cats:
        for lo,hi in BANDS.values():
            n=len(images)+1
            images.append({"id":n,"width":100,"height":100,"license":4})
            anns.append({"id":n,"image_id":n,"category_id":c["id"],"iscrowd":0,"segmentation":[[1,1,2,1,2,2]],"area":10000*(lo+hi)/2})
    return {"images":images,"annotations":anns,"categories":cats,"licenses":[{"id":4}]}

def test_deterministic_complete_selection():
    d=inventory();first=select(d);d["annotations"].reverse()
    assert first==select(d) and len(first)==18 and len({r[2]["image_id"] for r in first})==18
    d["images"][0]["license"]=1
    with pytest.raises(ValueError,match="No distinct eligible"):select(d)

def test_refusals_never_improve_quality():
    row={"status":"CONSISTENT","iou":.9,"dice":.95,"boundaryF1":.85,"elapsedMs":10}
    rows=[dict(row) for _ in range(18)]
    assert gate(metrics(rows),{"x":metrics(rows)})
    rows[0]["status"]="NO_CANDIDATE";rows[1]["status"]="NO_CANDIDATE"
    assert not gate(metrics(rows),{"x":metrics(rows)})
    rows[1]["status"]="INCONSISTENT"
    assert not gate(metrics(rows),{"x":metrics(rows)})

def test_verified_archive_rejects_corruption(tmp_path):
    from scripts.prepare_coco_photo_reference import verify_archive
    import hashlib
    path=tmp_path/"source.zip";path.write_bytes(b"valid")
    digest=hashlib.sha256(b"valid").hexdigest()
    verify_archive(path,5,digest)
    path.write_bytes(b"other")
    with pytest.raises(ValueError,match="SHA-256"):verify_archive(path,5,digest)
    with pytest.raises(ValueError,match="size"):verify_archive(path,6,digest)

def test_selected_image_member_is_read_without_extraction(tmp_path):
    from scripts.prepare_coco_photo_reference import image_inventory,read_image
    import zipfile
    path=tmp_path/"val.zip";name="000000000001.jpg"
    with zipfile.ZipFile(path,"w") as z:z.writestr("val2017/"+name,b"fixture")
    with zipfile.ZipFile(path) as z:
        files=image_inventory(z,{name})
        assert read_image(z,files,name)==b"fixture"
        with pytest.raises(ValueError,match="Unsafe"):read_image(z,files,"../bad.jpg")
        with pytest.raises(ValueError,match="inventory"):image_inventory(z,{name,"000000000002.jpg"})
    assert not (tmp_path/"val2017").exists()

def test_zip_path_traversal_rejected(tmp_path):
    from scripts.prepare_coco_photo_reference import image_inventory
    import zipfile
    path=tmp_path/"val.zip"
    with zipfile.ZipFile(path,"w") as z:z.writestr("../outside.jpg",b"x")
    with zipfile.ZipFile(path) as z:
        with pytest.raises(ValueError,match="path"):image_inventory(z,set())

def test_duplicate_member_rejected(tmp_path):
    from scripts.prepare_coco_photo_reference import image_inventory
    import zipfile
    path=tmp_path/"val.zip";name="000000000001.jpg"
    with zipfile.ZipFile(path,"w") as z:
        z.writestr("val2017/"+name,b"a")
        with pytest.warns(UserWarning,match="Duplicate"):z.writestr("val2017/"+name,b"b")
    with zipfile.ZipFile(path) as z:
        with pytest.raises(ValueError,match="Duplicate"):image_inventory(z,{name})

def test_matching_reassigns_to_recover_unique_images():
    from scripts.prepare_coco_photo_reference import match_slots,rank
    shared={"id":1,"image_id":1};other={"id":2,"image_id":2}
    # Find deterministic order with shared first; a second slot needs that image.
    while rank(shared)>rank(other):other["id"]+=1
    slots={("a","SMALL"):[shared,other],("b","SMALL"):[shared,dict(shared,id=3)]}
    matched=match_slots(slots)
    assert len(matched)==2 and len({a["image_id"] for a in matched.values()})==2

def test_relative_protocol_recovers_empty_absolute_band():
    from scripts.prepare_coco_photo_reference import RELATIVE,ABSOLUTE
    d=inventory()
    for a in d["annotations"]:
        if a["category_id"]==3 and a["area"]>=1500:a["area"]=1000
    diagnostic={}
    with pytest.raises(ValueError,match="bottle/LARGE"):select(d,diagnostic)
    assert diagnostic["absoluteInventory"]["bottle/LARGE"]["annotations"]==0
    report={};chosen=select(d,report,allow_relative=True)
    assert report["sizeProtocol"]==RELATIVE and report["relativeMatchedSlots"]==18
    assert len({r[3]["id"] for r in chosen})==18
    assert report["absoluteMatchedSlots"]==17
    assert report["selected"][-1]["category"]=="car"
    d["annotations"].reverse()
    again={};assert chosen==select(d,again,allow_relative=True) and report==again

def test_absolute_protocol_preferred_when_complete():
    from scripts.prepare_coco_photo_reference import ABSOLUTE
    diagnostic={};assert len(select(inventory(),diagnostic,allow_relative=True))==18
    assert diagnostic["sizeProtocol"]==ABSOLUTE and diagnostic["absoluteMatchedSlots"]==18

def test_raster_area_takes_precedence_over_published_area():
    from scripts.prepare_coco_photo_reference import fraction,absolute_band
    im={1:{"width":100,"height":100}}
    assert absolute_band(fraction({"image_id":1,"area":2000,"_rasterArea":150},im))=="SMALL"
