"""Seed real MOCK admission states and qualify SARA generation on the disposable data."""
import pytest

from backend.studio.mock_catalog import open_mock_catalog, workspace_for
from backend.studio.mock_outbox import MockOutbox
from backend.studio.service import DesktopStudio
from scripts.seed_sara_mock import seed


def test_sara_manual_fixture(tmp_path):
    root = tmp_path / "fresh"
    report = seed(root)
    assert report["synthetic"] and not report["humanAcceptance"]
    assert len(report["cases"]) == 3
    assert report["generatedAugmentations"] == 0
    marker = (root / "sara-smoke-fixtures.json").read_bytes()
    with pytest.raises(FileExistsError):
        seed(root)
    assert (root / "sara-smoke-fixtures.json").read_bytes() == marker
    authority = open_mock_catalog(root, {})
    session = authority.session("annotator-b", "plants")
    ready, edge, pending = report["cases"]
    with DesktopStudio(workspace_for(root, session)) as studio:
        MockOutbox(studio, session, authority)
        assert not any(a["kind"] == "AUGMENTED_IMAGE" for a in studio.list_assets())
        for case in report["cases"]:
            base = studio.get_asset(case["assetId"])
            assert base["status"] == "APPROVED" and base["operation"] == "PREPARE"
            assert (base["width"], base["height"]) == (512,512) and len(base["objects"]) == 2
        with pytest.raises(ValueError, match="PENDING_REVIEW"):
            studio.inspect_rotation_profile(pending["assetId"], pending["revision"], "LIGHT")
        plan = studio.inspect_rotation_profile(ready["assetId"], ready["revision"], "LIGHT")
        assert plan["report"]["admitted"] == 3
        children = studio.augment_rotation_profile(ready["assetId"], ready["revision"], "LIGHT",
                                                   confirmation_token=plan["confirmationToken"])
        assert len(children) == 3
        assert all((c["width"], c["height"], c["status"]) == (512,512,"DRAFT") for c in children)
        assert all(len(c["objects"]) == 2 and c["parentId"] == ready["assetId"] for c in children)
        plan = studio.inspect_rotation_profile(edge["assetId"], edge["revision"], "CUSTOM", step=45)
        assert plan["report"]["unsafe"] > 0
