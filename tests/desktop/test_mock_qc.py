"""Local preflight must inspect actual bytes and the selected saved revision."""
import pytest

from backend.studio.db import transaction
from backend.studio.mock_qc import inspect_revision
from backend.studio.service import Studio


def test_exact_revision_qc_and_corruption(tmp_path):
    with Studio(tmp_path / "workspace") as studio:
        asset = studio.list_assets()[0]
        initial = inspect_revision(studio, asset["id"], asset["revision"])
        assert not initial["preflightPassed"]
        saved = studio.save(asset["id"], asset["revision"], [
            {"id": "qc-object", "categoryId": "class-1",
             "points": [[20, 20], [80, 20], [80, 80], [20, 80]]}
        ])
        report = inspect_revision(studio, asset["id"], saved["revision"])
        assert report["preflightPassed"]
        assert not report["fullQcQualified"]
        with pytest.raises(ValueError, match="revision changed"):
            inspect_revision(studio, asset["id"], asset["revision"])
        with transaction(studio.db_path, write=True) as db:
            db.execute("UPDATE assets SET canonical_blob=? WHERE id=?", (b"broken", asset["id"]))
        failed = inspect_revision(studio, asset["id"], saved["revision"])
        assert not failed["preflightPassed"]
        assert failed["checks"][0][1] == "FAIL"
