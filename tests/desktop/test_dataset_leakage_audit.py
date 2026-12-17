import pytest
from scripts.audit_dataset_leakage import audit_lineage, strict


def record(n,split,**changes):
    r={"id":f"img{n}","user":"user1","split":split,"group":f"group{n}","source":f"source{n}",
       "sourceSha":f"{n:064x}","canonicalSha":f"{n+100:064x}",
       "dhash":0 if n==1 else 2**64-1}
    r.update(changes)
    return r


@pytest.mark.parametrize("field,value,kind",[
    ("group","group1","GROUP"),("source","source1","SOURCE_ID"),
    ("sourceSha",f"{1:064x}","SOURCE_SHA"),("canonicalSha",f"{101:064x}","CANONICAL_SHA"),
    ("ancestorShas",[f"{101:064x}"],"CANONICAL_SHA"),
])
def test_cross_split_exact_conflict(field,value,kind):
    report=audit_lineage([record(1,"TRAIN"),record(2,"TEST",**{field:value})])
    assert report["status"]=="FAIL"
    assert kind in {r["kind"] for r in report["exactLeakage"]}


def test_video_frame_and_ancestor_conflict():
    a=record(1,"TRAIN",videoSha="a"*64,frameSha="b"*64,ancestorIds=["root"])
    b=record(2,"VAL",videoSha="a"*64,frameSha="b"*64,ancestorIds=["root"])
    assert {"VIDEO_SHA","FRAME_SHA","ANCESTOR_ID"} <= {v["kind"] for v in audit_lineage([a,b])["exactLeakage"]}


def test_near_duplicates_require_review_not_approval():
    a=record(1,"TRAIN")
    b=record(2,"TEST",dhash=3)
    report=audit_lineage([a,b])
    assert report["status"]=="REVIEW_REQUIRED"
    assert report["perceptualCandidates"][0]["distance"]==2
    assert report["trainingAuthorized"] is False
    assert audit_lineage([a,record(2,"TEST")])["status"]=="PASS"
    assert audit_lineage([a,record(2,"TRAIN",dhash=0)])["status"]=="PASS"


def test_augmentation_not_silently_accepted():
    with pytest.raises(ValueError,match="Augmentation"):
        audit_lineage([record(1,"TRAIN",augmentation={"parent":"unknown"})])


@pytest.mark.parametrize("raw",[
    b'{"value":1e309}',
    b'{"value":-1e309}',
    b'{"value":[{"nested":1e309}]}',
    b'{"value":NaN}',
    b'{"value":Infinity}',
    b'{"value":-Infinity}',
])
def test_strict_rejects_nonfinite_json(raw):
    with pytest.raises(ValueError,match="Non-finite JSON"):
        strict(raw)


def test_strict_preserves_finite_numbers():
    assert strict(b'{"values":[1,-2,0.125,1e308]}')=={"values":[1,-2,0.125,1e308]}


def test_strict_still_rejects_duplicate_keys():
    with pytest.raises(ValueError,match="Duplicate JSON key"):
        strict(b'{"value":1,"value":2}')


@pytest.mark.parametrize("mode",["RGB","RGBA","L"])
@pytest.mark.parametrize("pattern",["flat","ascending","descending","mixed"])
def test_runtime_dhash_matches_independent_reader(mode,pattern):
    import io
    from PIL import Image
    from backend.studio.cv2d_dataset_recipe import perceptual_hash
    from scripts.audit_dataset_leakage import dhash
    im=Image.new("L",(64,48))
    im.putdata([100 if pattern=="flat" else
                4*x if pattern=="ascending" or (pattern=="mixed" and y>=24) else 252-4*x
                for y in range(48) for x in range(64)])
    out=io.BytesIO()
    im.convert(mode).save(out,format="PNG")
    raw=out.getvalue()
    expected={"flat":0,"ascending":0,"descending":2**64-1,"mixed":0xffffffff00000000}[pattern]
    assert perceptual_hash(raw)==dhash(raw)==expected


def test_runtime_dhash_rejects_noncanonical_input():
    import io
    from PIL import Image
    from backend.studio.cv2d_dataset_recipe import perceptual_hash
    from backend.studio.images import ImageImportError
    out=io.BytesIO()
    Image.new("RGB",(8,8)).save(out,format="JPEG")
    for raw in (b"not an image",out.getvalue()):
        with pytest.raises(ImageImportError):
            perceptual_hash(raw)
