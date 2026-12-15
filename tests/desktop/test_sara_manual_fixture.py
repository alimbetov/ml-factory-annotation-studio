"""Seed real MOCK admission states and qualify SARA generation on the disposable data."""
import io
import numpy as np
import pytest
from PIL import Image
from pycocotools import mask as coco_mask
from backend.studio.geometry import coco_stats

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
        original_bytes = studio.get_image(ready["sourceAssetId"])
        base_bytes = studio.get_image(ready["assetId"])
        base = studio.get_asset(ready["assetId"])
        plan = studio.inspect_rotation_profile(ready["assetId"], ready["revision"], "LIGHT")
        assert plan["report"]["admitted"] == 3
        angles = [row["parameters"]["degrees"] for row in plan["report"]["entries"]
                  if row["status"] == "ADMITTED"]
        assert angles == [90, 180, 270]
        children = studio.augment_rotation_profile(ready["assetId"], ready["revision"], "LIGHT",
                                                   confirmation_token=plan["confirmationToken"])
        assert len(children) == 3
        assert all((c["width"], c["height"], c["status"]) == (512,512,"DRAFT") for c in children)
        assert all(len(c["objects"]) == 2 and c["parentId"] == ready["assetId"] for c in children)
        with Image.open(io.BytesIO(original_bytes)) as source, Image.open(io.BytesIO(base_bytes)) as roi:
            base_pixels = np.asarray(roi).copy()
            np.testing.assert_array_equal(base_pixels, np.asarray(source)[256:768,256:768])
        for angle, child in zip(angles, children, strict=True):
            with Image.open(io.BytesIO(studio.get_image(child["id"]))) as image:
                np.testing.assert_array_equal(np.asarray(image), np.rot90(base_pixels, angle//90))
            source_masks = {o["categoryId"]: coco_mask.decode(coco_stats(o,512,512)["rle"])
                            for o in base["objects"]}
            child_masks = {o["categoryId"]: coco_mask.decode(coco_stats(o,512,512)["rle"])
                           for o in child["objects"]}
            assert child_masks.keys() == source_masks.keys()
            for category, mask in source_masks.items():
                np.testing.assert_array_equal(child_masks[category], np.rot90(mask, angle//90))
        assert studio.get_image(ready["sourceAssetId"]) == original_bytes
        assert studio.get_image(ready["assetId"]) == base_bytes
        repeat = studio.inspect_rotation_profile(ready["assetId"], ready["revision"], "LIGHT")
        assert repeat["report"]["admitted"] == 0 and repeat["report"]["duplicates"] == 3
        assert len([a for a in studio.list_assets() if a["kind"]=="AUGMENTED_IMAGE"]) == 3
        plan = studio.inspect_rotation_profile(edge["assetId"], edge["revision"], "CUSTOM", step=45)
        assert plan["report"]["unsafe"] > 0
        assert any(row["status"] == "UNSAFE" and "SARA_SOURCE_OUT_OF_BOUNDS" in row["reason"]
                   for row in plan["report"]["entries"])
