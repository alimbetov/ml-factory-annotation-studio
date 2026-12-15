import io
import json
import zipfile
import pytest
from PIL import Image
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache, snapshot_bytes
from backend.studio.service import Studio
from backend.studio.geometry import mask_from_array
from scripts.inspect_coco_submission import inspect_submission, digest
from test_prepared_submission import archive_bytes
import numpy as np


@pytest.mark.parametrize("kind",["POLYGON","MASK","NEGATIVE"])
@pytest.mark.parametrize("mlh915",[False,True],ids=["legacy","mlH915"])
def test_actual_package_independent_consumer(tmp_path,kind,mlh915):
    authority=MockCatalog(tmp_path,mlh915=mlh915)
    session=MockSession("annotator-a","plants")
    registry=TaxonomyAuthority(authority)
    admin="taxonomy-admin-plants"
    row,(_,raw)=registry.admin_current(admin)
    tax=json.loads(raw)
    tax["taxonomyVersion"]="2.0.0"
    tax["materialRules"]={"minCategories":1,"maxCategories":1,"negativeAllowed":True}
    registry.activate(admin,row["generation"],snapshot_bytes(tax))
    descriptor,tax_raw=registry.current(session)
    with Studio(workspace_for(tmp_path,session)) as studio:
        source=authority.list_sources(session,media="IMAGE")[0]
        authority.change_lease(session,source.task_id,0,"claim")
        asset=MockIntake(studio,session,authority).receive(source)[0]
        key=asset["id"]
        cache=TaxonomyCache(studio,session,authority)
        cache.store(descriptor,tax_raw)
        studio.bind_project_taxonomy(cache,descriptor,key,["PL-LEAF"])
        if kind=="NEGATIVE":
            draft=studio.mark_negative(key,0)
        else:
            obj={"id":"spot","categoryId":"PL-DAMAGE","points":[[2,2],[12,2],[12,12],[2,12]]}
            if kind=="MASK":
                with Image.open(io.BytesIO(studio.get_image(key))) as image:
                    w,h=image.size
                arr=np.zeros((h,w),dtype=np.uint8)
                arr[2:12,2:12]=1
                arr[4:6,4:6]=0
                arr[15:18,15:18]=1
                obj={"id":"spot","categoryId":"PL-DAMAGE","geometryType":"MASK","maskRle":mask_from_array(arr,w,h)}
            draft=studio.save(key,0,[obj])
        approved=studio.approve_mock(key,draft["revision"])
        job=MockOutbox(studio,session,authority).stage(key,approved["revision"])
        raw=archive_bytes(studio,job)
        result=inspect_submission(raw)
        assert result["instances"]==(0 if kind=="NEGATIVE" else 1)
        assert result["disposition"]==("NEGATIVE" if kind=="NEGATIVE" else "ANNOTATED")
        if mlh915:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                ann=json.loads(z.read("annotation.json"));coco=json.loads(z.read("instances.coco.json"))
            assert ann["schemaVersion"]=="2.0.0"
            assert {c["id"] for c in coco["categories"]}=={2001000,2002000}
            assert all(a["category_id"]==2002000 for a in coco["annotations"])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files={name:z.read(name) for name in z.namelist()}
    coco=json.loads(files["instances.coco.json"])
    if kind=="NEGATIVE":
        coco["images"]=[]
    else:
        coco["annotations"][0]["area"]+=1
    files["instances.coco.json"]=json.dumps(coco).encode()
    manifest=json.loads(files["manifest.json"])
    for f in manifest["files"]:
        data=files[f["path"]]
        f.update(sha256=digest(data),sizeBytes=len(data))
    files["manifest.json"]=json.dumps(manifest).encode()
    files["checksums.sha256"]="".join(digest(files[k])+"  "+k+"\n" for k in sorted(set(files)-{"checksums.sha256"})).encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_STORED) as z:
        for k,v in files.items():
            z.writestr(k,v)
    with pytest.raises(ValueError,match="Area/bbox mismatch|COCO image inventory"):
        inspect_submission(output.getvalue())

@pytest.mark.parametrize("counts",["1","~","P","0","!"])
def test_reject_invalid_rle_before_native_decoder(counts):
    from scripts.inspect_coco_submission import bounded_rle
    with pytest.raises(ValueError,match="RLE"):
        bounded_rle(counts,16,16)
