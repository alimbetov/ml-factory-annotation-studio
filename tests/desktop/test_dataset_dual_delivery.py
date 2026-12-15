import io,json,uuid,zipfile
from pathlib import Path
import pytest
from jsonschema import Draft202012Validator
from backend.studio.mock_catalog import open_mock_catalog
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_dataset_delivery import MockDatasetDelivery,validate_pair
from backend.studio.images import digest
from scripts.seed_sara_mock import seed

def test_dual_delivery_reviewed_snapshot_retry_and_schema(tmp_path):
    root=tmp_path/"authority";fixture=seed(root)
    authority=open_mock_catalog(root,{})
    reviewer=fixture["reviewer"];user=fixture["user"];registry=MockDatasetRegistry(authority)
    case=fixture["cases"][0]
    _,raw=registry.review.preview(reviewer,user,case["operationId"])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        group=json.loads(z.read("metadata.json"))["groupId"]
    refs=[(user,case["operationId"])]
    registry.create(reviewer,"dual",0,refs,{group:"TRAIN"})
    delivery=MockDatasetDelivery(registry,reviewer)
    preview=delivery.stage("dual",1)
    package=preview["packageId"]
    assert uuid.UUID(package).version==7 and preview["state"]=="STAGED"
    assert package in preview["files"]["archive"] and package in preview["files"]["summary"]
    assert preview["summary"]["summary"]["totalImageCount"]==1
    assert preview["summary"]["summary"]["totalInstanceCount"]==case["objects"]
    assert preview["summary"]["summary"]["independentGroupCount"]==1
    assert preview["summary"]["dimensions"][0]["width"]==512
    assert preview["summary"]["splits"]["VAL"]["totalImageCount"]==0
    schema=Path(__file__).resolve().parents[2]/"docs/contracts/dataset-summary-1.0.0.schema.json"
    Draft202012Validator(json.loads(schema.read_text(encoding="utf-8"))).validate(preview["summary"])
    row=delivery._record(package)
    assert digest(row["archive"])==preview["archiveSha256"]
    with zipfile.ZipFile(io.BytesIO(row["archive"])) as z:
        assert z.read("dataset-summary.json")==row["summary"]
        assert json.loads(z.read("manifest.json"))["packageId"]==package
    with pytest.raises(ValueError,match="External summary"):
        validate_pair(row["archive"],b"{}",fixture["project"],package)
    def interrupted():raise RuntimeError("lost response")
    with pytest.raises(RuntimeError,match="lost response"):delivery.send(package,after_commit=interrupted)
    restarted=MockDatasetDelivery(registry,reviewer)
    again=restarted.stage("dual",1)
    assert again["packageId"]==package and again["state"]=="ACCEPTED"
    assert restarted.send(package)==again["receipt"]
    paths=restarted.save_files(package,tmp_path)
    assert Path(paths["archive"]).read_bytes()==row["archive"]
    assert Path(paths["summary"]).read_bytes()==row["summary"]
    assert restarted.save_files(package,tmp_path)==paths
    Path(paths["summary"]).unlink()
    assert restarted.save_files(package,tmp_path)==paths
    Path(paths["summary"]).write_bytes(b"{}")
    with pytest.raises(ValueError,match="Existing file differs"):
        restarted.save_files(package,tmp_path)
    assert Path(paths["summary"]).read_bytes()==b"{}"
    registry.create(reviewer,"dual",1,refs,{group:"TRAIN"})
    assert restarted.stage("dual",2)["packageId"]!=package
    with pytest.raises(ValueError):
        MockDatasetDelivery(registry,"reviewer-industrial").preview(package)

def test_dual_delivery_sara_multiclass_and_overlap(tmp_path):
    from backend.studio.mock_catalog import workspace_for
    from backend.studio.mock_outbox import MockOutbox
    from backend.studio.project_taxonomy import TaxonomyCache,TaxonomyAuthority
    from backend.studio.service import DesktopStudio
    from backend.studio.preparation import Recipe
    from backend.studio.source_local import register
    from PIL import Image
    root=tmp_path/"full";fixture=seed(root)
    authority=open_mock_catalog(root,{})
    reviewer=fixture["reviewer"];user=fixture["user"];session=authority.session(user,fixture["project"])
    registry=MockDatasetRegistry(authority);review=registry.review
    ready=fixture["cases"][0];edge=fixture["cases"][1]
    def group_for_op(op):
        _,raw=review.preview(reviewer,user,op)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:return json.loads(z.read("metadata.json"))["groupId"]
    train_group=group_for_op(ready["operationId"]);val_group=group_for_op(edge["operationId"])
    refs=[(user,ready["operationId"]),(user,edge["operationId"])]
    # Seed taxonomy may not allow negative; use the existing approved second
    # group as VAL, and test negative counts separately with a synthetic oracle.
    with DesktopStudio(workspace_for(root,session)) as studio:
        outbox=MockOutbox(studio,session,authority)
        cache=TaxonomyCache(studio,session,authority)
        descriptor,raw=TaxonomyAuthority(authority).current(session);cache.store(descriptor,raw)
        plan=studio.inspect_rotation_profile(ready["assetId"],ready["revision"],"LIGHT")
        children=studio.augment_rotation_profile(ready["assetId"],ready["revision"],"LIGHT",confirmation_token=plan["confirmationToken"])
        assert len(children)==3
        for child in children:
            child=studio.set_material_categories(cache,child["id"],child["revision"],["PL-LEAF"])
            child=studio.approve_mock(child["id"],child["revision"],coverage_confirmed=True)
            job=outbox.stage(child["id"],child["revision"]);receipt=outbox.send(job["id"])
            review.claim(reviewer,user,job["id"],receipt["receiptId"])
            review.decide(reviewer,user,job["id"],receipt["receiptId"],"APPROVED","Synthetic dual-file regression")
            refs.append((user,job["id"]))
    splits={train_group:"TRAIN",val_group:"VAL"}
    registry.create(reviewer,"family-dual",0,refs,splits)
    delivery=MockDatasetDelivery(registry,reviewer);p=delivery.stage("family-dual",1)
    counts=p["summary"]["summary"]
    assert counts==dict(originalSourceCount=2,independentGroupCount=2,canonicalImageCount=2,
                        augmentedImageCount=3,totalImageCount=5,totalInstanceCount=10,negativeImageCount=0)
    assert p["summary"]["splits"]["TRAIN"]["totalImageCount"]==4
    assert p["summary"]["splits"]["VAL"]["totalImageCount"]==1
    assert p["summary"]["splits"]["TEST"]["totalImageCount"]==0
    positive=[c for c in p["summary"]["classDistribution"] if c["totalInstanceCount"]]
    assert len(positive)==2
    assert all(c["canonicalInstanceCount"]==2 and c["augmentedInstanceCount"]==3 and c["independentGroupCount"]==2 for c in positive)
    receipt=delivery.send(p["packageId"]);assert delivery.send(p["packageId"])==receipt
    # A new version legitimately overlaps an old snapshot; UUID is not a
    # material identity. The contract requires server dedup by revision key.
    registry.create(reviewer,"family-dual",1,refs,splits)
    p2=delivery.stage("family-dual",2)
    assert p2["packageId"]!=p["packageId"] and p2["summary"]["summary"]==counts
    with pytest.raises(ValueError,match="split conflict|SARA_TRAIN_ONLY"):
        registry.create(reviewer,"family-dual",2,refs,{train_group:"TEST",val_group:"VAL"})
