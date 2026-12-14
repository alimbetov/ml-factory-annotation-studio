"""Physical dataset export, schema/checksum/COCO consumer, no overwrite."""
import io
import json
from pathlib import Path
import zipfile

import pytest
from PIL import Image
from jsonschema import Draft202012Validator, FormatChecker
from pycocotools.coco import COCO

from backend.studio.images import digest
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_dataset import MockDatasetRegistry
from backend.studio.mock_dataset_export import build, write
from backend.studio.mock_submission import checksums
from backend.studio.service import Studio
from test_mock_dataset import submit, REVIEWER

def test_physical_export(tmp_path):
    authority = MockCatalog(tmp_path/"authority")
    session = MockSession("annotator-a","plants")
    refs,groups = [],[]
    with Studio(workspace_for(authority.root,session)) as studio:
        MockIntake(studio,session,authority)
        for i in range(3):
            path = tmp_path/f"img{i}.png"
            Image.new("RGB",(64,64),(i*50,100,200)).save(path)
            ref,group = submit(studio,authority,session,path)
            refs.append(ref); groups.append(group)
    registry = MockDatasetRegistry(authority)
    snapshot = registry.create(REVIEWER,"dataset",0,refs,dict(zip(groups,("TRAIN","VAL","TEST"))))
    raw = build(registry,REVIEWER,"dataset",1)
    assert raw == build(registry,REVIEWER,"dataset",1)
    streamed=io.BytesIO()
    assert build(registry,REVIEWER,"dataset",1,output=streamed) is None
    assert streamed.getvalue()==raw
    with pytest.raises(ValueError):
        write(registry,REVIEWER,"dataset",1,authority.root/"forbidden.zip")
    destination = tmp_path/"dataset.zip"
    result = write(registry,REVIEWER,"dataset",1,destination)
    assert result["sha256"] == digest(raw) and destination.read_bytes() == raw
    from scripts.audit_dataset_leakage import audit_archive
    with pytest.raises(ValueError,match="Reviewed observation manifest required"):
        audit_archive(destination,require_observations=True)
    audit=audit_archive(destination)
    assert audit["status"]=="REVIEW_REQUIRED"  # flat images share a dHash
    assert audit["counts"]=={"TRAIN":1,"VAL":1,"TEST":1}
    assert not audit["exactLeakage"] and len(audit["perceptualCandidates"])==3
    assert audit["trainingAuthorized"] is False
    with pytest.raises(ValueError,match="exists"):
        write(registry,REVIEWER,"dataset",1,destination)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        data = {n:z.read(n) for n in z.namelist()}
        assert data.pop("checksums.sha256") == checksums(data)
        manifest = json.loads(data.pop("manifest.json"))
        schema = Path(__file__).resolve().parents[2]/"docs/contracts/annotation-package-manifest-2.0.0.schema.json"
        Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")),format_checker=FormatChecker()).validate(manifest)
        assert {e["path"] for e in manifest["files"]} == set(data)
        for entry in manifest["files"]:
            assert digest(data[entry["path"]]) == entry["sha256"]
            assert len(data[entry["path"]]) == entry["sizeBytes"]
        assert digest(data["dataset-version.json"]) == snapshot["manifestSha256"]
        assert not json.loads(data["qc-report.json"])["trainingEligible"]
        coco = COCO()
        coco.dataset = json.loads(data["instances.json"])
        coco.createIndex()
        assert len(coco.imgs) == len(coco.anns) == 3
        for annotation in coco.anns.values():
            assert int(coco.annToMask(annotation).sum()) == annotation["area"]
        for split in ("TRAIN","VAL","TEST"):
            part = json.loads(data[f"{split}/instances.json"])
            assert len(part["images"]) == len(part["annotations"]) == 1
            assert split+"/"+part["images"][0]["file_name"] in data
    with pytest.raises(ValueError):
        build(registry,"reviewer-industrial","dataset",1)
