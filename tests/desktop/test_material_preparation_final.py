"""Material preparation R3/R4/R6: executable current controls and explicit open gate.

The strict XFAIL is a missing product requirement, not acceptance evidence.
No LIVE endpoint, domain policy or new exchange wire format is simulated here.
"""
import io
import json

import numpy as np
import pytest
from PIL import Image

from backend.studio.db import transaction
from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.preparation import Recipe
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache, snapshot_bytes
from backend.studio.service import DesktopStudio


def source(studio, tmp_path):
    path = tmp_path / "source.png"
    y, x = np.indices((160, 240))
    pixels = np.stack((30+x%160, 40+y%150, 50+(x+y)%140), axis=-1).astype(np.uint8)
    Image.fromarray(pixels).save(path)
    return studio.import_file(path)


@pytest.mark.parametrize("recipe", [
    Recipe(rotation=15, crop=(0, 0, 96, 64)),
    Recipe(crop=(40, 40, 96, 64), output=(96, 96), fit="LETTERBOX"),
], ids=["expanded-rotation", "letterbox-padding"])
def test_unsafe_standardization_cannot_seed_sara(tmp_path, recipe):
    with DesktopStudio(tmp_path / "work") as studio:
        root = source(studio, tmp_path)
        original = studio.get_image(root["id"])
        try:
            base = studio.prepare_image(root["id"], 0, recipe)
        except ValueError as exc:
            # The future earlier gate may reject before any canonical child exists.
            assert "STANDARDIZATION_QUALITY_GATE" in str(exc)
            assert studio.get_image(root["id"]) == original
            return
        pixels = np.asarray(Image.open(io.BytesIO(studio.get_image(base["id"]))))
        assert (pixels[:, :, :3] == 0).all(axis=2).any()
        draft = studio.save(base["id"], 0, [{
            "id": "spot", "categoryId": "class-1",
            "points": [[30, 28], [45, 28], [45, 40], [30, 40]],
        }])
        approved = studio.approve_mock(base["id"], draft["revision"])
        before = {a["id"] for a in studio.list_assets()}
        with pytest.raises(ValueError, match="SARA requires a direct 1:1 crop"):
            studio.inspect_rotation_profile(base["id"], approved["revision"], "LIGHT")
        assert {a["id"] for a in studio.list_assets()} == before
        assert studio.get_image(root["id"]) == original


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="R3 OPEN: synthetic source padding is still admitted before annotation")
@pytest.mark.parametrize("recipe", [
    Recipe(rotation=15, crop=(0, 0, 96, 64)),
    Recipe(crop=(40, 40, 96, 64), output=(96, 96), fit="LETTERBOX"),
], ids=["expanded-rotation", "letterbox-padding"])
def test_standardization_gate_rejects_synthetic_pixels_before_annotation(tmp_path, recipe):
    with DesktopStudio(tmp_path / "work") as studio:
        root = source(studio, tmp_path)
        before = {a["id"] for a in studio.list_assets()}
        original = studio.get_image(root["id"])
        rejected = False
        try:
            studio.prepare_image(root["id"], 0, recipe)
        except ValueError as exc:
            if "STANDARDIZATION_QUALITY_GATE" not in str(exc):
                raise
            rejected = True
        # An XPASS requires explicitly removing the XFAIL and qualifying the gate.
        assert rejected, "R3 gate must reject artificial pixel regions before persistence"
        assert {a["id"] for a in studio.list_assets()} == before
        assert studio.get_image(root["id"]) == original


def test_project_sara_requires_attribute_recheck_and_unsupported_exchange_is_atomic(tmp_path):
    """Current safe behavior; not proof of inheritance policy or SARA delivery."""
    import cv2  # mandatory dependency in the three-OS desktop CI
    authority = MockCatalog(tmp_path)
    session = MockSession("annotator-a", "plants")
    registry = TaxonomyAuthority(authority)
    row, (_, raw) = registry.admin_current("taxonomy-admin-plants")
    snapshot = json.loads(raw)
    snapshot["taxonomyVersion"] = "2.0.0"
    snapshot["attributeDefinitions"] = [{
        "attributeId": "severity", "name": "severity", "scope": "INSTANCE",
        "categoryIds": ["PL-DAMAGE"], "type": "INT", "required": True,
        "constraints": {"min": 1, "max": 5},
    }]
    registry.activate("taxonomy-admin-plants", row["generation"], snapshot_bytes(snapshot))
    descriptor, raw = registry.current(session)

    with DesktopStudio(workspace_for(tmp_path, session)) as studio:
        cache = TaxonomyCache(studio, session, authority)
        cache.store(descriptor, raw)
        remote = authority.list_sources(session, media="IMAGE")[0]
        authority.change_lease(session, remote.task_id, 0, "claim")
        root = MockIntake(studio, session, authority).receive(remote)[0]
        studio.bind_project_taxonomy(cache, descriptor, root["id"], ["PL-LEAF"])
        assert root["width"] >= 64 and root["height"] >= 48
        roi = ((root["width"]-64)//2, (root["height"]-48)//2, 64, 48)
        base = studio.prepare_image(root["id"], 0, Recipe(crop=roi))
        studio.set_material_categories(cache, base["id"], 0, ["PL-LEAF"])
        obj = {"id": "spot", "categoryId": "PL-DAMAGE",
               "points": [[8, 9], [22, 9], [22, 20], [8, 20]]}
        draft = studio.save(base["id"], 0, [obj])
        values = {"material": {}, "instances": {"spot": {"severity": 3}}}
        edited = studio.set_semantic_attributes(base["id"], draft["revision"], values)
        parent = studio.approve_mock(base["id"], edited["revision"])
        child = studio.augment_parameterized(parent["id"], parent["revision"],
                    "ROTATE_AFFINE", {"degrees": 180, "photometric": []})
        assert child["status"] == "DRAFT"
        assert [(x["id"], x["categoryId"]) for x in child["objects"]] == [("spot", "PL-DAMAGE")]
        assert child["groupId"] == root["groupId"]
        assert studio.semantic_attributes(parent["id"])["values"] == values
        assert "severity" not in studio.semantic_attributes(child["id"])["values"]["instances"].get("spot", {})
        with pytest.raises(ValueError, match="REQUIRED_ATTRIBUTE"):
            studio.approve_mock(child["id"], child["revision"], coverage_confirmed=True)
        assert studio.get_asset(child["id"])["revision"] == child["revision"]
        reviewed = studio.set_semantic_attributes(child["id"], child["revision"],
                    {"material": {}, "instances": {"spot": {"severity": 4}}})
        with pytest.raises(ValueError, match="SARA_COVERAGE_REVIEW_REQUIRED"):
            studio.approve_mock(child["id"], reviewed["revision"])
        approved = studio.approve_mock(child["id"], reviewed["revision"], coverage_confirmed=True)
        assert studio.semantic_attributes(parent["id"])["values"] == values
        assert studio.semantic_attributes(approved["id"])["values"]["instances"]["spot"]["severity"] == 4
        outbox = MockOutbox(studio, session, authority)
        # R6 is not delivered. Do not mistake a blocked stage for a server receipt.
        with pytest.raises(ValueError, match="Only PREPARE canonical descendants supported"):
            outbox.stage(approved["id"], approved["revision"])
        assert outbox.jobs() == []
        with transaction(authority.db) as db:
            assert db.execute("SELECT count(*) FROM semantic_mock_receipts").fetchone()[0] == 0
        assert studio.get_asset(approved["id"])["status"] == "APPROVED"
