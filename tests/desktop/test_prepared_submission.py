"""SOURCE-R1A: real preparation, annotation, freeze, receiver replay and review."""
import io
import json
import zipfile

import pytest
from jsonschema import Draft202012Validator
from pathlib import Path

from backend.studio.db import transaction
from backend.studio.images import digest
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.mock_submission import validate, checksums
from backend.studio.preparation import Recipe
from backend.studio.source_groups import group_for
from backend.studio.project_taxonomy import TaxonomyCache, fixture_snapshot
from backend.studio.service import Studio


def setup_prepared(studio, authority, session, depth=1):
    source = authority.list_sources(session, media="IMAGE")[0]
    authority.change_lease(session, source.task_id, 0, "claim")
    root = MockIntake(studio, session, authority).receive(source)[0]
    cache = TaxonomyCache(studio, session, authority)
    descriptor, raw = fixture_snapshot(session)
    cache.store(descriptor, raw)
    studio.bind_project_taxonomy(cache, descriptor, root["id"], ["PL-LEAF"])
    asset = root
    for _ in range(depth):
        asset = studio.prepare_image(asset["id"], 0, Recipe(rotation=90, output=(256,256), fit="LETTERBOX"))
        studio.set_material_categories(cache, asset["id"], 0, ["PL-LEAF"])
    draft = studio.save(asset["id"], 0, [{"id":"spot","categoryId":"PL-DAMAGE",
                         "points":[[10,10],[40,10],[40,40],[10,40]]}])
    return root, studio.approve_mock(asset["id"], draft["revision"]), source


def archive_bytes(studio, job):
    with transaction(studio.db_path) as db:
        return db.execute("SELECT archive FROM semantic_outbox WHERE id=?", (job["id"],)).fetchone()[0]


def rehash(raw, change):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        payload = {name:z.read(name) for name in z.namelist()}
    meta = json.loads(payload["metadata.json"])
    change(meta)
    payload["metadata.json"] = json.dumps(meta).encode()
    manifest = json.loads(payload["manifest.json"])
    for entry in manifest["files"]:
        if entry["path"] == "metadata.json":
            entry.update(sha256=digest(payload["metadata.json"]), sizeBytes=len(payload["metadata.json"]))
    payload["manifest.json"] = json.dumps(manifest).encode()
    payload.pop("checksums.sha256")
    payload["checksums.sha256"] = checksums(payload)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        for name, data in payload.items():
            z.writestr(name, data)
    return out.getvalue()


@pytest.mark.parametrize("depth", [1, 2])
def test_prepared_source_round_trip(tmp_path, depth):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    with Studio(workspace_for(tmp_path, session)) as studio:
        root, asset, source = setup_prepared(studio, authority, session, depth)
        outbox = MockOutbox(studio, session, authority)
        job = outbox.stage(asset["id"], asset["revision"])
        raw = archive_bytes(studio, job)
        info = validate(raw, session, authority)
        assert info["sourceId"] == source.id and info["taskId"] == source.task_id
        assert info["preparation"]["rootImageId"] == root["id"]
        assert len(info["preparation"]["chain"]) == depth
        assert info["preparation"]["chain"][-1]["imageId"] == asset["id"]
        assert root["groupId"] == asset["groupId"]
        assert info["groupId"] == group_for(authority, session, source)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            meta = json.loads(z.read("metadata.json"))
            assert meta["format"] == "MLF_MOCK_SEMANTIC_SUBMISSION_7"
            assert meta["split"] == "UNASSIGNED"
            assert meta["rawDisposition"] == "SERVER_EXISTING"
            schema = Path(__file__).resolve().parents[2] / "docs/contracts/annotation-package-manifest-2.0.0.schema.json"
            Draft202012Validator(json.loads(schema.read_text(encoding="utf-8"))).validate(json.loads(z.read("manifest.json")))
        receipt = outbox.send(job["id"])
        assert outbox.send(job["id"]) == receipt
        assert MockReview(authority).preview("reviewer-plants", session.user_id, job["id"])[1] == raw


@pytest.mark.parametrize("tamper", [
    lambda m: m["preparation"]["chain"][0]["metadata"]["recipe"].update(rotation=180),
    lambda m: m["preparation"]["chain"][0].update(parentImageId="foreign"),
    lambda m: m["preparation"].update(rootCanonicalSha256="0"*64),
    lambda m: m["preparation"]["chain"][0]["metadata"].update(engine="unverified"),
    lambda m: m["preparation"]["chain"][0]["metadata"].update(steps=[]),
    lambda m: m.update(format="MLF_MOCK_SEMANTIC_SUBMISSION_1"),
])
def test_rehashed_preparation_tamper(tmp_path, tamper):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    with Studio(workspace_for(tmp_path, session)) as studio:
        _, asset, _ = setup_prepared(studio, authority, session)
        job = MockOutbox(studio, session, authority).stage(asset["id"], asset["revision"])
        with pytest.raises(ValueError):
            validate(rehash(archive_bytes(studio, job), tamper), session, authority)


def test_changed_local_recipe_blocks_send(tmp_path):
    session = MockSession("annotator-a", "plants")
    authority = MockCatalog(tmp_path)
    with Studio(workspace_for(tmp_path, session)) as studio:
        _, asset, _ = setup_prepared(studio, authority, session)
        outbox = MockOutbox(studio, session, authority)
        job = outbox.stage(asset["id"], asset["revision"])
        with transaction(studio.db_path, write=True) as db:
            row = db.execute("SELECT recipe_json FROM preparation_recipes WHERE asset_id=?", (asset["id"],)).fetchone()
            meta = json.loads(row[0])
            meta["recipe"]["rotation"] = 180
            db.execute("UPDATE preparation_recipes SET recipe_json=? WHERE asset_id=?", (json.dumps(meta), asset["id"]))
        with pytest.raises(ValueError, match="Frozen source lineage changed"):
            outbox.send(job["id"])
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0] == 0
