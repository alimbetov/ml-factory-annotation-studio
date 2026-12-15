"""Create disposable, explicitly synthetic MOCK SARA manual-test data.

No writes to an existing workspace, no bypass of domain admission, no models.
Run with the pilot Python environment from the repository root.
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from backend.studio.mock_catalog import open_mock_catalog, workspace_for
from backend.studio.mock_intake import MockIntake
from backend.studio.mock_outbox import MockOutbox
from backend.studio.mock_review import MockReview
from backend.studio.preparation import Recipe
from backend.studio.project_taxonomy import TaxonomyAuthority, TaxonomyCache
from backend.studio.service import DesktopStudio
from backend.studio.source_local import register

CASES = (
    ("SARA-01-READY", 256, 256, True),
    ("SARA-02-EDGE", 0, 0, True),
    ("SARA-03-PENDING", 256, 256, False),
)


def synthetic_image(path, x, y, variant):
    image = Image.new("RGB", (1024, 1024))
    draw = ImageDraw.Draw(image)
    for row in range(1024):
        draw.line((0, row, 1023, row), fill=(90 + row // 16, 115 + variant * 8, 75 + row // 20))
    # Two asymmetric, separated objects and an orientation marker outside their masks.
    shapes = [
        ("healthy", "PL-HEALTHY", (110, 130, 230, 200), (38, 122, 50)),
        ("damage", "PL-DAMAGE", (275, 300, 340, 390), (190, 87, 37)),
    ]
    objects = []
    for identifier, category, (a, b, c, d), color in shapes:
        draw.rectangle((x+a, y+b, x+c-1, y+d-1), fill=color)
        objects.append({"id": identifier, "categoryId": category,
                        "points": [[a,b],[c,b],[c,d],[a,d]]})
    draw.polygon([(x+55,y+45),(x+95,y+45),(x+55,y+80)], fill=(220,220,160))
    image.save(path)
    return objects


def seed(root):
    root = Path(root).expanduser().resolve()
    # mkdir(exist_ok=False) prevents reuse even after a partially failed seed.
    root.mkdir(parents=True, exist_ok=False)
    media = root / "synthetic-inputs"
    media.mkdir()
    authority = open_mock_catalog(root, {})
    session = authority.session("annotator-b", "plants")
    reviewer = "reviewer-plants"
    rows = []
    with DesktopStudio(workspace_for(root, session)) as studio:
        MockIntake(studio, session, authority)
        outbox = MockOutbox(studio, session, authority)
        review = MockReview(authority)
        descriptor, raw = TaxonomyAuthority(authority).current(session)
        cache = TaxonomyCache(studio, session, authority)
        cache.store(descriptor, raw)
        for variant, (name, x, y, approve) in enumerate(CASES):
            path = media / (name + ".png")
            objects = synthetic_image(path, x, y, variant)
            original = studio.import_file(path)
            studio.bind_project_taxonomy(cache, descriptor, original["id"], ["PL-LEAF"])
            base = studio.prepare_image(original["id"], 0, Recipe(crop=(x,y,512,512)))
            studio.set_material_categories(cache, base["id"], 0, ["PL-LEAF"])
            draft = studio.save(base["id"], 0, objects)
            base = studio.approve_mock(base["id"], draft["revision"])
            source = register(studio, session, authority, base["id"], confirmed=True)
            authority.change_lease(session, source.task_id, 0, "claim")
            job = outbox.stage(base["id"], base["revision"])
            receipt = outbox.send(job["id"])
            if approve:
                review.claim(reviewer, session.user_id, job["id"], receipt["receiptId"])
                review.decide(reviewer, session.user_id, job["id"], receipt["receiptId"],
                              "APPROVED", "Synthetic SARA manual fixture; not human quality evidence")
            rows.append({"case": name, "name": base["name"], "assetId": base["id"],
                         "sourceAssetId": original["id"], "revision": base["revision"],
                         "operationId": job["id"], "receiptId": receipt["receiptId"],
                         "roi": [x,y,512,512], "review": "APPROVED" if approve else "PENDING_REVIEW",
                         "objects": len(base["objects"])})
    report = {"mode": "MOCK", "synthetic": True, "humanAcceptance": False,
              "workspace": str(root), "user": session.user_id, "project": session.project_id,
              "reviewer": reviewer, "cases": rows, "generatedAugmentations": 0}
    (root / "sara-smoke-fixtures.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path, help="New disposable directory; must not exist")
    args = parser.parse_args()
    try:
        report = seed(args.workspace)
    except FileExistsError:
        parser.exit(2, "Workspace exists. Choose a new directory; existing files were not replaced.\n")
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
