"""Read-only independent audit of a bounded physical MOCK dataset export.

Exact identities are blocking; perceptual matches are review candidates only.
Does not certify biological/subject independence, authorize training, or modify splits.
"""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import zipfile

from PIL import Image

SPLITS={"TRAIN","VAL","TEST"}
MAX_BYTES=512*1024*1024
SHA=re.compile(r"[0-9a-f]{64}")
ORIGINS={"LOCAL_IMAGE","SERVER_IMAGE","LOCAL_VIDEO","SERVER_VIDEO"}


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def strict(raw):
    def pairs(items):
        result={}
        for k,v in items:
            require(k not in result,"Duplicate JSON key")
            result[k]=v
        return result
    def invalid(value):
        raise ValueError("Non-finite JSON")
    def finite_float(value):
        result=float(value)
        require(math.isfinite(result),"Non-finite JSON")
        return result
    return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,
                      parse_constant=invalid,parse_float=finite_float)


def token(value):
    require(isinstance(value,str) and bool(value) and len(value)<=128,"Invalid lineage identity")
    return value


def sha(value):
    require(isinstance(value,str) and SHA.fullmatch(value),"Invalid lineage digest")
    return value


def dhash(png):
    with Image.open(io.BytesIO(png)) as im:
        require(im.format=="PNG" and im.n_frames==1 and 0<im.width*im.height<=60_000_000,"Invalid canonical image")
        gray=im.convert("L").resize((9,8),Image.Resampling.LANCZOS)
        pixels=list(gray.getdata())
    value=0
    for y in range(8):
        for x in range(8):
            value=(value<<1)|int(pixels[y*9+x]>pixels[y*9+x+1])
    return value


def audit_lineage(records,threshold=5):
    require(type(threshold) is int and 0<=threshold<=16,"Invalid dHash threshold")
    require(0<len(records)<=100,"Dataset size limit")
    seen={}
    exact=[]
    ids=set()
    def link(kind,key,record):
        identity=(kind,key)
        old=seen.setdefault(identity,record)
        if old["split"]!=record["split"]:
            exact.append({"kind":kind,"first":old["id"],"second":record["id"]})
    for r in records:
        i=token(r["id"]); split=r["split"]
        require(i not in ids and split in SPLITS,"Duplicate image or invalid split")
        ids.add(i)
        for kind,key in (("GROUP",token(r["group"])),("SOURCE_ID",token(r["source"])),
                         ("SOURCE_SHA",sha(r["sourceSha"])),("CANONICAL_SHA",sha(r["canonicalSha"]))):
            link(kind,key,r)
        # Local image/ancestor IDs are scoped by annotator. Hashes are project-wide.
        for ancestor in r.get("ancestorIds",[]):
            link("ANCESTOR_ID",(token(r["user"]),token(ancestor)),r)
        for value in r.get("ancestorShas",[]):
            link("ANCESTOR_SHA",sha(value),r)
            link("CANONICAL_SHA",value,r)
        if r.get("videoSha") is not None:
            link("VIDEO_SHA",sha(r["videoSha"]),r)
            link("SOURCE_SHA",r["videoSha"],r)
        if r.get("frameSha") is not None:
            link("FRAME_SHA",sha(r["frameSha"]),r)
        if r.get("augmentation") is not None:
            # Unknown legacy augmentation contracts remain unsupported.
            raise ValueError("Augmentation publication unsupported")
        if r.get("saraBase") is not None:
            require(split=="TRAIN","SARA_TRAIN_ONLY")
            base=r["saraBase"]
            link("ANCESTOR_ID",(token(r["user"]),token(base["id"])),r)
            link("CANONICAL_SHA",sha(base["sha"]),r)
        require(type(r["dhash"]) is int and 0<=r["dhash"]<2**64,"Invalid perceptual hash")
    candidates=[]
    for idx,a in enumerate(records):
        for b in records[idx+1:]:
            if a["split"]==b["split"]:
                continue
            distance=(a["dhash"]^b["dhash"]).bit_count()
            if distance<=threshold:
                candidates.append({"first":a["id"],"second":b["id"],"distance":distance})
    return {"status":"FAIL" if exact else "REVIEW_REQUIRED" if candidates else "PASS",
            "exactLeakage":exact,"perceptualCandidates":candidates,"dHashThreshold":threshold,
            "counts":{s:sum(r["split"]==s for r in records) for s in sorted(SPLITS)},
            "trainingAuthorized":False}


def check_polygon_coordinates(components,width,height):
    """Reject out-of-bounds vertices before COCO rasterization can clip them."""
    import math
    require(isinstance(components,list) and bool(components),"Empty polygon components")
    for flat in components:
        require(isinstance(flat,list) and len(flat)>=6 and len(flat)%2==0,
                "Invalid polygon coordinate count")
        require(all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=(width if i%2==0 else height)
                    for i,v in enumerate(flat)), "Polygon coordinate outside image")


def audit_archive(path,threshold=5,*,observation_manifest=None,require_observations=False):
    require(not require_observations or observation_manifest is not None,"Reviewed observation manifest required")
    path=Path(path)
    require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=MAX_BYTES,"Archive size/type")
    with path.open("rb") as stream:
        archive_sha=hashlib.file_digest(stream,"sha256").hexdigest()
    with zipfile.ZipFile(path) as z:
        infos=z.infolist()
        names=[i.filename for i in infos]
        require(len(names)==len(set(names)) and len(names)<=210 and
                all(i.compress_type==zipfile.ZIP_STORED and not i.is_dir() and not i.flag_bits&1
                    and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",i.filename)
                    and not {".",".."}&set(i.filename.split("/")) for i in infos)
                and sum(i.file_size for i in infos)<=MAX_BYTES,"Archive inventory")
        def read(name,limit=64*1024*1024):
            require(name in names and z.getinfo(name).file_size<=limit,"Missing or oversized member")
            return z.read(name)
        manifest_raw=read("manifest.json")
        m=strict(manifest_raw)
        require(m["schemaVersion"]=="2.0.0" and m["packageType"]=="DATASET_EXPORT","Unsupported package")
        files=m["files"]
        by_path={f["path"]:f for f in files}
        require(len(files)==len(by_path) and set(by_path)==set(names)-{"manifest.json","checksums.sha256"},"Manifest inventory")
        digests={"manifest.json":digest(manifest_raw)}
        for name,f in by_path.items():
            with z.open(name) as stream:
                actual=hashlib.file_digest(stream,"sha256").hexdigest()
            require(actual==f["sha256"] and z.getinfo(name).file_size==f["sizeBytes"],"Manifest integrity")
            digests[name]=actual
        expected="".join(digests[k]+"  "+k+"\n" for k in sorted(digests)).encode()
        require(read("checksums.sha256")==expected,"Checksum inventory")
        snapshot=strict(read("dataset-version.json"))
        qc=strict(read("qc-report.json"))
        require(snapshot["schemaVersion"]=="MOCK_DATASET_SNAPSHOT_1" and snapshot["mode"]=="MOCK"
                and snapshot["projectId"]==m["projectId"] and snapshot["trainingEligible"] is False
                and qc["trainingEligible"] is False
                and qc["datasetManifestSha256"]==digests["dataset-version.json"]
                and snapshot["taxonomySha256"]==digests["taxonomy.json"],"Snapshot identity")
        items={i["imageId"]:i for i in snapshot["items"]}
        require(len(items)==len(snapshot["items"]) and 0<len(items)<=100,"Snapshot items")
        records=[]
        image_paths=set()
        annotations_by_path={}
        from pycocotools.coco import COCO
        from pycocotools import mask as cm
        import numpy as np
        taxonomy=strict(read("taxonomy.json"))
        category_mapping={c["categoryId"]:c["cocoId"] for c in taxonomy["categories"]
                          if c["active"] and c["assignable"] and c["scope"] in ("INSTANCE","BOTH")}
        require(len(set(category_mapping.values()))==len(category_mapping),"Duplicate taxonomy COCO ID")
        for f in files:
            if f["kind"] not in ("CANONICAL_IMAGE","AUGMENTED_IMAGE"):
                continue
            i=items[f["imageId"]]
            p=strict(read(f["provenancePath"]))
            meta=p["submissionMetadata"]; ann=p["annotation"]; image=ann["image"]
            from scripts.category_wire_independent import validate_category_profile
            validate_category_profile(ann,meta,taxonomy)
            require(p["datasetItem"]==i and i["sourceOrigin"] in ORIGINS
                    and f["split"] in SPLITS and f["split"]==i["split"] and
                    f["path"].startswith(f["split"]+"/images/")
                    and f["sourceAssetId"]==i["sourceId"] and f["groupId"]==i["groupId"]
                    and f["annotationRevision"]==i["annotationRevision"]==ann["revision"]
                    and f["sha256"]==i["imageSha256"]==image["sha256"]
                    and f["imageId"]==image["imageId"] and f["imageVersion"]==image["imageVersion"]
                    and (f["width"],f["height"])==(image["width"],image["height"])
                    and meta["image"]==image and meta["projectId"]==m["projectId"]
                    and meta["split"]=="UNASSIGNED" and meta["taxonomySha256"]==snapshot["taxonomySha256"]
                    and all(meta[k]==i[k] for k in ("groupId","sourceId","sourceVersion","sourceSha256","sourceOrigin","userId")),
                    "Provenance/snapshot mismatch")
            r={"id":i["imageId"],"user":i["userId"],"split":i["split"],"group":i["groupId"],
               "source":i["sourceId"],"sourceSha":i["sourceSha256"],"canonicalSha":i["imageSha256"],
               "ancestorIds":[i["imageId"]],"ancestorShas":[],"dhash":dhash(read(f["path"]))}
            derived=meta.get("format")=="MLF_MOCK_SEMANTIC_SUBMISSION_8"
            require(derived==(f["kind"]=="AUGMENTED_IMAGE"),"SARA manifest kind mismatch")
            require(derived==("sara" in meta),"SARA evidence mismatch")
            if derived:
                require(r["split"]=="TRAIN","SARA_TRAIN_ONLY")
            with Image.open(io.BytesIO(read(f["path"]))) as decoded:
                require(decoded.format=="PNG" and decoded.size==(f["width"],f["height"]),"COCO image dimensions mismatch")
                decoded.load()
            annotations_by_path[f["path"]]=(ann, f["width"],f["height"])
            prep=meta.get("preparation")
            require(not derived or isinstance(prep,dict),"SARA preparation required")
            if prep is not None:
                previous=token(prep["rootImageId"]); value=sha(prep["rootCanonicalSha256"])
                ancestors=[previous]; hashes=[value]
                require(1<=len(prep["chain"])<=8,"Preparation depth")
                for edge in prep["chain"]:
                    child=token(edge["imageId"]); md=edge["metadata"]
                    require(edge["parentImageId"]==previous and child not in ancestors and
                            md["inputSha256"]==value,"Preparation chain mismatch")
                    previous=child; value=sha(md["outputSha256"])
                    ancestors.append(child); hashes.append(value)
                if derived:
                    evidence=meta["sara"]
                    recipe=evidence["recipe"]
                    ctx=recipe["sourceAware"]
                    require(len(prep["chain"])==1 and evidence["coverageConfirmed"] is True
                            and evidence["baseImageId"]==previous and previous!=r["id"]
                            and type(evidence["baseRevision"]) is int and evidence["baseRevision"]>0
                            and recipe["operation"]=="ROTATE_AFFINE" and recipe["canvas"]=="SOURCE_ROI_FIXED"
                            and ctx["policy"]=="SARA_FIXED_CENTER_1_TO_1_V1"
                            and ctx["sourceAssetId"]==prep["rootImageId"]
                            and ctx["sourceCanonicalSha256"]==prep["rootCanonicalSha256"]
                            and ctx["sourceSha256"]==r["sourceSha"]
                            and ctx["baseAssetId"]==previous and ctx["baseCanonicalSha256"]==value
                            and recipe["inputSha256"]==value and recipe["outputSha256"]==r["canonicalSha"]
                            and recipe["inputSize"]==recipe["outputSize"]==ctx["targetSize"]==[f["width"],f["height"]],
                            "SARA recipe lineage mismatch")
                    token(evidence["baseReceiptId"]);token(evidence["baseOperationId"]);sha(evidence["baseArchiveSha256"])
                    r["saraBase"]={"id":previous,"sha":value,"operation":evidence["baseOperationId"],
                                   "receipt":evidence["baseReceiptId"],"archive":evidence["baseArchiveSha256"],
                                   "revision":evidence["baseRevision"]}
                    ancestors.append(r["id"]);hashes.append(r["canonicalSha"])
                else:
                    require(previous==r["id"] and value==r["canonicalSha"],"Preparation terminal mismatch")
                r.update(ancestorIds=ancestors,ancestorShas=hashes)
            frame=meta.get("videoFrame")
            if i["sourceOrigin"].endswith("VIDEO"):
                require(isinstance(frame,dict) and frame["sourceVideoSha256"]==i["sourceSha256"]==f.get("sourceVideoSha256")
                        and frame["timestampStatus"]=="VERIFIED","Video lineage mismatch")
                require(frame["canonicalSha256"]==(prep["rootCanonicalSha256"] if prep else r["canonicalSha"]),"Video canonical mismatch")
                r.update(videoSha=frame["sourceVideoSha256"],frameSha=frame["frameSha256"])
            else:
                require(frame is None and "sourceVideoSha256" not in f,"Unexpected video lineage")
            records.append(r)
            image_paths.add(f["path"])
        require(len(records)==len(items) and {r["id"] for r in records}==set(items),"Export item coverage")
        coco=strict(read("instances.json"))
        rows=coco["images"]
        require(len(rows)==len(image_paths) and {r["file_name"] for r in rows}==image_paths
                and len({r["id"] for r in rows})==len(rows),"COCO image coverage")
        for r in records:
            if "saraBase" in r:
                b=r["saraBase"]
                if b["id"] in items:
                    base=items[b["id"]]
                    require(base["operationId"]==b["operation"] and base["receiptId"]==b["receipt"]
                            and base["archiveSha256"]==b["archive"] and base["annotationRevision"]==b["revision"]
                            and base["imageSha256"]==b["sha"] and base["userId"]==r["user"]
                            and base["sourceSha256"]==r["sourceSha"] and base["groupId"]==r["group"]
                            and base["split"]=="TRAIN","SARA base snapshot mismatch")
        # Independent COCO raster consumer; no calls to Studio geometry/export.
        require(len({a["id"] for a in coco["annotations"]})==len(coco["annotations"]),"Duplicate COCO annotation ID")
        require({a["image_id"] for a in coco["annotations"]}<={r["id"] for r in rows},"Unknown COCO image")
        require({c["id"] for c in coco["categories"]}==set(category_mapping.values())
                and len(coco["categories"])==len(category_mapping),"COCO taxonomy mismatch")
        consumer=COCO();consumer.dataset=coco;consumer.createIndex()
        instances=0
        for row in rows:
            ann,w,h=annotations_by_path[row["file_name"]]
            require((row["width"],row["height"])==(w,h),"COCO image dimensions mismatch")
            actual=consumer.loadAnns(consumer.getAnnIds(imgIds=[row["id"]]))
            expected=ann["instances"]
            require(len(actual)==len(expected),"COCO instance count mismatch")
            for obj,wire in zip(actual,expected,strict=True):
                from scripts.category_wire_independent import instance_category
                require(obj["category_id"]==instance_category(ann,wire,taxonomy) and obj["iscrowd"]==wire["iscrowd"]==0,
                        "COCO category mismatch")
                g=wire["geometry"]
                if g["type"]=="POLYGON":
                    components=[[v for xy in poly for v in xy] for poly in g["components"]]
                    check_polygon_coordinates(components,w,h)
                    rle=cm.merge(cm.frPyObjects(components,h,w))
                elif g["type"]=="MASK_RLE":
                    require(g["size"]==[h,w],"Provenance RLE dimensions mismatch")
                    rle={"size":g["size"],"counts":g["counts"].encode("ascii")}
                else:
                    raise ValueError("Unsupported provenance geometry")
                expected_mask=cm.decode(rle)
                segmentation=obj["segmentation"]
                if isinstance(segmentation,list):
                    check_polygon_coordinates(segmentation,w,h)
                else:
                    require(isinstance(segmentation,dict) and segmentation.get("size")==[h,w],
                            "COCO RLE dimensions mismatch")
                mask=consumer.annToMask(obj)
                require(mask.shape==(h,w) and np.array_equal(mask,expected_mask),"COCO mask mismatch")
                require(type(obj["area"]) in (int,float) and obj["area"]==int(mask.sum())>0
                        and obj["bbox"]==[float(v) for v in cm.toBbox(rle)],"COCO area/bbox mismatch")
                instances+=1
        for split in sorted(SPLITS):
            part=strict(read(split+"/instances.json"))
            expected_rows=[dict(r,file_name=r["file_name"][len(split)+1:]) for r in rows if r["file_name"].startswith(split+"/")]
            row_ids={r["id"] for r in expected_rows}
            require(part["images"]==expected_rows and part["categories"]==coco["categories"] and
                    part["annotations"]==[a for a in coco["annotations"] if a["image_id"] in row_ids],"Split COCO mismatch")
        report=audit_lineage(records,threshold)
        report.update(scope="MOCK_EXPORT_LEAKAGE_AUDIT_NOT_TRAINING_ADMISSION",archiveSha256=archive_sha,
                      datasetManifestSha256=digests["dataset-version.json"],datasetId=snapshot["datasetId"],
                      datasetVersion=snapshot["version"],augmentationPublication="SARA_TRAIN_ONLY" if any("saraBase" in r for r in records) else "NONE",
                      independentCoco={"images":len(rows),"instances":instances,"status":"PASS"},
                      domainObservationCoverage="NOT_VERIFIED")
        if observation_manifest is not None:
            from scripts.audit_observation_groups import verify_observations
            declared=verify_observations(records,observation_manifest,archive_sha,digests["dataset-version.json"])
            report["observationAudit"]=declared
            report["domainObservationCoverage"]="DECLARED_ONLY"
            if declared["status"]=="FAIL":report["status"]="FAIL"
        return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("report",type=Path)
    p.add_argument("--threshold",type=int,default=5)
    p.add_argument("--observations",type=Path,help="Reviewed source-to-observation manifest bound to exact archive")
    p.add_argument("--require-observations",action="store_true",help="Fail closed without a complete observation manifest")
    a=p.parse_args()
    if a.report.exists():
        p.error("Report already exists")
    try:
        observations=None
        if a.observations is not None:
            require(a.observations.is_file() and not a.observations.is_symlink() and a.observations.stat().st_size<=1024*1024,"Observation manifest size/type")
            observations=strict(a.observations.read_bytes())
        result=audit_archive(a.archive,a.threshold,observation_manifest=observations,require_observations=a.require_observations)
    except Exception as exc:
        result={"status":"FAIL","error":str(exc),"trainingAuthorized":False}
    result["sha"]=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    with a.report.open("x",encoding="utf-8") as out:
        json.dump(result,out,indent=2,allow_nan=False)
        out.write("\n")
    if result["status"]!="PASS":
        raise SystemExit(2 if result["status"]=="REVIEW_REQUIRED" else 1)


if __name__=="__main__":
    main()
