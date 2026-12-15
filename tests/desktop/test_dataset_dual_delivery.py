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
