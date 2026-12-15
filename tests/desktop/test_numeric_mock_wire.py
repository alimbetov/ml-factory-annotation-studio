"""Actual local-image MOCK outbox path, plus wire mutation controls."""
import copy
import io
import json
import zipfile
import pytest
from PIL import Image
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_submission import validate
from backend.studio.project_taxonomy import TaxonomyCache,TaxonomyAuthority
from backend.studio.service import Studio
from backend.studio.source_local import register
from backend.studio.category_wire import decode_package
from scripts.category_wire_independent import instance_category
from test_prepared_submission import archive_bytes


@pytest.mark.parametrize("mlh915",[False,True])
def test_numeric_mock_full_base_exchange(tmp_path,mlh915):
    authority=MockCatalog(tmp_path/"authority",numeric_taxonomy=not mlh915,mlh915=mlh915)
    session=MockSession("annotator-a","plants")
    descriptor,raw=TaxonomyAuthority(authority).current(session)
    assert descriptor.taxonomy_id==("plants-mlh915-h9-333-taxonomy" if mlh915 else "plants-numeric-taxonomy")
    path=tmp_path/"image.png"
    Image.new("RGB",(64,64),(42,101,180)).save(path)
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        asset=studio.import_file(path)
        cache=TaxonomyCache(studio,session,authority)
        cache.store(descriptor,raw)
        studio.bind_project_taxonomy(cache,descriptor,asset["id"],["PL-LEAF"])
        draft=studio.save(asset["id"],0,[{"id":"spot","categoryId":"PL-DAMAGE",
               "points":[[5,5],[20,5],[20,20],[5,20]]}])
        approved=studio.approve_mock(asset["id"],draft["revision"])
        source=register(studio,session,authority,asset["id"],confirmed=True)
        authority.change_lease(session,source.task_id,0,"claim")
        outbox=MockOutbox(studio,session,authority)
        job=outbox.stage(asset["id"],approved["revision"])
        package=archive_bytes(studio,job)
        with zipfile.ZipFile(io.BytesIO(package)) as z:
            ann,meta,coco=[json.loads(z.read(n)) for n in ("annotation.json","metadata.json","instances.coco.json")]
        assert ann["schemaVersion"]=="2.0.0"
        item=ann["instances"][0]
        assert item["category_code"]=="002002000" and item["category_title"]=="Повреждение"
        assert "categoryId" not in item and "category_id" not in item
        assert "materialCategoryIds" not in meta
        assert meta["materialCategoryReferences"]==[{"category_code":"001001000","category_title":"Лист"}]
        assert instance_category(ann,item,json.loads(raw))==coco["annotations"][0]["category_id"]==(2002000 if mlh915 else 2)
        if mlh915:
            assert meta["categoryCodeProfile"]=="H9_333_V1"
            for profile in (None,"H12_3333_V1","H9_2223_V1"):
                changed=copy.deepcopy(meta)
                changed["categoryCodeProfile"]=profile
                with pytest.raises(ValueError,match="profile"):
                    decode_package(descriptor,raw,ann,changed)
        assert validate(package,session,authority)["instances"][0]["categoryId"]=="PL-DAMAGE"
        for key,value in [("categoryId","PL-DAMAGE"),("category_id",2),("category_title","wrong"),
                          ("category_code",2002000),("category_code","002001000")]:
            changed=copy.deepcopy(ann);changed["instances"][0][key]=value
            with pytest.raises(ValueError):
                decode_package(descriptor,raw,changed,meta)
        changed=copy.deepcopy(meta);changed["materialCategoryIds"]=["PL-LEAF"]
        with pytest.raises(ValueError):
            decode_package(descriptor,raw,ann,changed)
        changed=copy.deepcopy(ann);changed["schemaVersion"]="1.0.0"
        with pytest.raises(ValueError,match="downgrade"):
            decode_package(descriptor,raw,changed,meta)
        receipt=outbox.send(job["id"])
        assert outbox.send(job["id"])==receipt
        assert MockReview(authority).preview("reviewer-plants",session.user_id,job["id"])[0]==receipt
    assert TaxonomyAuthority(MockCatalog(authority.root,numeric_taxonomy=not mlh915,mlh915=mlh915)).current(session)==(descriptor,raw)
    with pytest.raises(ValueError,match="separate fresh"):
        MockCatalog(authority.root,numeric_taxonomy=mlh915,mlh915=not mlh915)


def test_existing_legacy_registry_not_rewritten(tmp_path):
    authority=MockCatalog(tmp_path)
    session=MockSession("annotator-a","plants")
    old=TaxonomyAuthority(authority).current(session)
    with pytest.raises(ValueError,match="separate fresh"):
        MockCatalog(tmp_path,numeric_taxonomy=True)
    assert TaxonomyAuthority(authority).current(session)==old
