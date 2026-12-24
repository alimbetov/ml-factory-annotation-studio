"""Prepare G0 COCO-17 candidate manifest, not human-reviewed ground truth.

Uses the same pinned COCO archives as prepare_coco_photo_reference.py.
No images are written or distributed; rights/attribution, exhaustive coverage,
subject grouping and domain review must be independently confirmed.
"""
import argparse
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import zipfile

from PIL import Image
from backend.studio.images import import_image
from backend.studio.training_class_mapping import canonical

ARCHIVES = (
    (252907541, "113a836d90195ee1f884e704da6304dfaaecff1f023f49b6ca93c4aaae470268"),
    (815585330, "4f7e2ccb2866ec5041993c9cf2a952bbed69647b115d0f74da7ce8f4bef82f05"),
)
MIRROR_REVISION = "5200d2cffae8121713bec767b4693bdafc0eeb0b"
MEMBER = "annotations/person_keypoints_val2017.json"
SEED = "MLF-AS-KEYPOINTS-G0-COCO17-v1"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def verify(path, expected):
    size, digest = expected
    if not path.is_file() or path.is_symlink() or path.stat().st_size != size:
        raise ValueError("archive path/size mismatch")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError("archive digest mismatch")


def candidate_manifest(annotations, images):
    verify(annotations, ARCHIVES[0])
    verify(images, ARCHIVES[1])
    with zipfile.ZipFile(annotations) as archive:
        info = archive.getinfo(MEMBER)
        if info.file_size > 50_000_000:
            raise ValueError("annotation size limit")
        raw = archive.read(info)
    data = json.loads(raw)
    category, = data["categories"]
    names = category["keypoints"]
    assert category["id"] == 1 and category["name"] == "person" and len(set(names)) == len(names) == 17
    flip = [names.index("right_" + n[5:] if n.startswith("left_") else
                        "left_" + n[6:] if n.startswith("right_") else n) for n in names]
    assert all(flip[flip[i]] == i for i in range(17))
    edges = {tuple(sorted((a-1, b-1))) for a,b in category["skeleton"]}
    assert len(edges) == 19 and all(0 <= a < b < 17 for a,b in edges)
    assert {tuple(sorted((flip[a], flip[b]))) for a,b in edges} == edges
    schema = {"orderedNames": names, "skeletonOneBased": category["skeleton"],
              "hflipZeroBased": flip, "hflipBasis": "explicit left/right source-name pairing; domain review pending"}
    by_image = defaultdict(list)
    for a in data["annotations"]:
        by_image[a["image_id"]].append(a)
    ims = {v["id"]: v for v in data["images"]}
    assert len(ims) == len(data["images"]) == 5000 and len(data["annotations"]) == 11004
    license4 = next(x for x in data["licenses"] if x["id"] == 4)

    def eligible(a, im):
        if a["category_id"] != 1 or a["iscrowd"] != 0 or not 0 < a["num_keypoints"] <= 17:
            return False
        x,y,w,h = a["bbox"]
        if w <= 0 or h <= 0 or len(a["keypoints"]) != 51:
            return False
        triples = list(zip(*[iter(a["keypoints"])]*3))
        return (sum(v > 0 for _,_,v in triples) == a["num_keypoints"] and
                all(type(v) is int and v in (0,1,2) and (
                    (v == 0 and xx == yy == 0) or
                    (v > 0 and 0 <= xx <= im["width"]-1 and 0 <= yy <= im["height"]-1
                     and x <= xx < x+w and y <= yy < y+h))
                    for xx,yy,v in triples))

    pools = defaultdict(list)
    for image_id, rows in by_image.items():
        im = ims[image_id]
        if im["license"] != 4 or not rows or not all(eligible(a,im) for a in rows):
            continue
        v = [v for a in rows for v in a["keypoints"][2::3]]
        if len(rows) == 1 and all(x == 2 for x in v):
            pools["single_visible"].append(image_id)
        if len(rows) == 1 and 1 in v and 0 not in v:
            pools["single_occluded"].append(image_id)
        if len(rows) == 1 and 0 in v and 2 in v:
            pools["single_unlocated"].append(image_id)
        if len(rows) == 2 and 1 in v and all(a["num_keypoints"] >= 5 for a in rows):
            pools["two_instances_occluded"].append(image_id)

    selected, seen = [], set()
    with zipfile.ZipFile(images) as archive:
        names_in_zip = [x.filename for x in archive.infolist() if not x.is_dir()]
        assert len(names_in_zip) == len(set(names_in_zip)) == 5000
        assert set(names_in_zip) == {"val2017/"+im["file_name"] for im in ims.values()}
        for label in ("single_visible","single_occluded","single_unlocated","two_instances_occluded"):
            ranked = sorted(pools[label], key=lambda i: (sha(f"{SEED}:{label}:{i}".encode()), i))
            for i in ranked:
                if i in seen:
                    continue
                im = ims[i]
                info = archive.getinfo("val2017/"+im["file_name"])
                if not 0 < info.file_size <= 16*1024*1024 or info.flag_bits & 1:
                    continue
                raw_image = archive.read(info)
                with Image.open(io.BytesIO(raw_image)) as source:
                    if source.format != "JPEG" or source.size != (im["width"], im["height"]) or source.getexif().get(274,1) != 1:
                        continue
                canonical_image = import_image(raw_image)
                assert (canonical_image["width"],canonical_image["height"]) == (im["width"],im["height"])
                rows = sorted(by_image[i],key=lambda a:a["id"])
                selected.append({"stratum":label,"candidatePoolSize":len(pools[label]),
                    "imageId":i,"member":info.filename,"dimensions":[im["width"],im["height"]],
                    "sourceSha256":sha(raw_image),"canonicalImageSha256":canonical_image["canonicalSha256"],
                    "flickrSource":im.get("flickr_url"),"cocoSource":im.get("coco_url"),
                    "sourceLicenseMetadata":license4,"imageRightsAndAttributionVerified":False,
                    "imageGroupCandidate":f"coco-val2017-{i}","subjectGroupingVerified":False,
                    "annotations":[{"id":a["id"],"recordCanonicalSha256":sha(canonical(a)),
                                    "numKeypoints":a["num_keypoints"],
                                    "visibilityCounts":[a["keypoints"][2::3].count(v) for v in (0,1,2)]}
                                   for a in rows],
                    "independentLandmarkReview":False,"exhaustiveCoverageReview":False})
                seen.add(i)
                break
            else:
                raise ValueError("no suitable candidate: "+label)
    return {"purpose":"G0_REFERENCE_CANDIDATES_ONLY","admittedForTraining":False,
            "mirrorRevision":MIRROR_REVISION,"annotationArchiveSha256":ARCHIVES[0][1],
            "imageArchiveSha256":ARCHIVES[1][1],"annotationMember":MEMBER,
            "annotationMemberSha256":sha(raw),"annotationLicense":"CC BY 4.0 (COCO annotation terms)",
            "annotationAttribution":"COCO Consortium, https://cocodataset.org/dataset/termsofuse.htm",
            "selectionSeed":SEED,"candidateSamplingNote":"Five supervised slots per instance for the two-person sample is a selection criterion only, not a runtime policy threshold.","sourceSchema":schema,"sourceSchemaSha256":sha(canonical(schema)),
            "sourceImageCount":len(ims),"sourceAnnotationCount":len(data["annotations"]),
            "candidates":selected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations",type=Path)
    parser.add_argument("images",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    result = candidate_manifest(args.annotations,args.images)
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
    print("G0 COCO candidate count:",len(result["candidates"]))
