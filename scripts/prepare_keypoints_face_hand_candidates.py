"""Verify four public-photo candidates locally; no image or ground truth output."""
import argparse
import hashlib
import json
from pathlib import Path

from backend.studio.images import import_image

# Source identities selected for this qualification, not a training dataset.
CANDIDATES = {
    "File:A hand.jpg": ("hand", "Khunou S"),
    "File:Face-1511873.jpg": ("face", "Engin_Akyurt"),
    "File:Human hand.jpg": ("hand", "FrognerSvart"),
    "File:Right hand palm against wall.jpg": ("hand", "OpalYosutebito"),
}


def prepare(root):
    raw_metadata = (root / "commons.json").read_bytes()
    pages = json.loads(raw_metadata)["query"]["pages"]
    by_title = {p["title"]: p for p in pages.values()}
    if set(by_title) != set(CANDIDATES):
        raise ValueError("unexpected candidate set")
    records = []
    for title, (kind, author) in sorted(CANDIDATES.items()):
        info = by_title[title]["imageinfo"][0]
        meta = info["extmetadata"]
        license_url = meta["LicenseUrl"]["value"]
        if (meta["LicenseShortName"]["value"] != "CC0"
                or license_url != "http://creativecommons.org/publicdomain/zero/1.0/deed.en"
                or meta.get("Restrictions", {}).get("value", "")):
            raise ValueError("unexpected source license metadata")
        raw = (root / title[5:].replace(" ", "_")).read_bytes()
        if len(raw) != info["size"] or hashlib.sha1(raw).hexdigest() != info["sha1"]:
            raise ValueError("source byte identity mismatch")
        image = import_image(raw)
        if (image["width"], image["height"]) != (info["width"], info["height"]):
            raise ValueError("canonical image dimension mismatch")
        records.append({
            "title": title, "kind": kind, "sourceAuthor": author,
            "sourcePage": info["descriptionurl"], "sourceUrl": info["url"].split("?")[0],
            "sourceLicense": "CC0-1.0", "sourceLicenseUrl": license_url,
            "sourceSha1": info["sha1"], "sourceSha256": hashlib.sha256(raw).hexdigest(),
            "sourceBytes": len(raw), "canonicalSha256": image["canonicalSha256"],
            "width": image["width"], "height": image["height"],
            "referenceLabels": None, "independentLandmarkReview": False,
            "permissionForIntendedUseConfirmed": False, "coverageReviewed": False,
            "subjectGroupingReviewed": False, "trainingAdmitted": False,
        })
    return {"status": "DECODED_CANDIDATES_ONLY", "sourceMetadataSha256":
            hashlib.sha256(raw_metadata).hexdigest(), "records": records,
            "limitations": ["CC0 metadata concerns copyright, not personal likeness or consent.",
                            "Unannotated photos are not reference ground truth.",
                            "No image bytes redistributed; no training or production admission."]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("images", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.write_text(json.dumps(prepare(a.images), sort_keys=True, indent=2)+"\n",
                        encoding="utf-8")


if __name__ == "__main__":
    main()
