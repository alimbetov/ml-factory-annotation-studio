"""Independent ZIP/target reader for the explicit CV2D recipe export version.

Validates actual pixels and targets, not the producer's target-building code.
A standalone file cannot establish current authority or authorize training.
"""
import hashlib
import io
import zipfile
from collections import Counter
import numpy as np
from PIL import Image
from pycocotools import mask as masks
from shapely.geometry import MultiPoint, Polygon

from .cv2d_dataset_recipe import validate_frozen, SPLITS
from .cv2d_task_policy import verify_policy, verify_evidence_set
from .project_taxonomy import Descriptor, parse_snapshot
from .training_class_mapping import canonical, digest, json_object, require, verify_cv2d_mapping


def _same(actual,expected):
    # Distinguish true from 1, and exact serialized numeric representation.
    return canonical(actual)==canonical(expected)


def _read_mask(z,path,w,h):
    with Image.open(io.BytesIO(z.read(path))) as im:
        require(im.format=="PNG" and im.size==(w,h) and im.n_frames==1,"RECIPE_READER_MASK")
        return np.asarray(im).copy()


def _rle(seg,w,h):
    if isinstance(seg,dict):
        require(_same(seg["size"],[h,w]),"RECIPE_READER_RLE_SIZE")
        return {"size":[h,w],"counts":seg["counts"].encode("ascii")}
    return masks.merge(masks.frPyObjects(seg,h,w))


def _check_target(z, target, policy, mapping, facts, rev, split, annotation, by_id, paths, mask_path):
    profile=policy["taskProfile"];w,h=rev["width"],rev["height"]
    classes=mapping["classes"];indices={c["category_code"]:c["training_class_index"] for c in classes}
    objects=rev["objects"]
    require(len(objects)==len(annotation),"RECIPE_READER_OBJECT_COUNT")
    if profile=="CLASSIFICATION":
        labels=[facts["classStates"][c["category_code"]] for c in classes]
        if policy["classificationMode"]=="SINGLE_LABEL":
            require(labels.count("POSITIVE")==1 and "UNKNOWN" not in labels,"RECIPE_READER_SINGLE")
            expected=labels.index("POSITIVE")
        else:
            expected={"target":[int(x=="POSITIVE") for x in labels],
                      "supervisionMask":[int(x!="UNKNOWN") for x in labels]}
        require(_same(target,{"classification":expected}) and len(paths)==1,"RECIPE_READER_CLASSIFICATION")
        return
    if profile=="SEMANTIC_SEGMENTATION":
        ignore=mapping["ignore_index"];initial=0 if facts["pixelCoverage"]=="WHOLE_DOMAIN" else ignore
        require(_same(target,{"maskPath":mask_path,"pixelCoverage":facts["pixelCoverage"],"backgroundIndex":0,
                         "ignoreIndex":ignore,"dtype":"uint8" if ignore==255 else "uint16"})
                and paths[1:]==[mask_path],"RECIPE_READER_SEMANTIC_FIELDS")
        expected=np.full((h,w),initial,dtype=np.uint8 if ignore==255 else np.uint16)
        for obj,ann in zip(objects,annotation):
            active=masks.decode(_rle(ann["segmentation"],w,h)).astype(bool)
            index=indices[by_id[obj["categoryId"]]["code"]]
            require(np.all((expected[active]==initial)|(expected[active]==index)),"RECIPE_READER_SEMANTIC_CONFLICT")
            expected[active]=index
        actual=_read_mask(z,mask_path,w,h)
        require(actual.dtype==expected.dtype and np.array_equal(actual,expected),"RECIPE_READER_SEMANTIC_PIXELS")
        return
    if profile=="ANOMALY_DETECTION":
        condition=facts["conditionStatus"];truth=facts["pixelTruth"]
        require(condition in ("NORMAL","ANOMALOUS") and (split!="TRAIN" or condition=="NORMAL"),
                "RECIPE_READER_ANOMALY_TRAIN")
        full=truth in ("VERIFIED_EMPTY","VERIFIED_COMPLETE_MASK")
        expected={"conditionStatus":condition,"conditionIndex":int(condition=="ANOMALOUS"),"pixelTruth":truth,
                  "normalFitCandidate":split=="TRAIN","pixelEvaluationCandidate":split!="TRAIN" and full}
        if full:
            expected.update(maskPath=mask_path,dtype="uint8")
            require(paths[1:]==[mask_path],"RECIPE_READER_ANOMALY_MASK_PATH")
            pixels=np.zeros((h,w),dtype=np.uint8)
            for obj,ann in zip(objects,annotation):
                if by_id[obj["categoryId"]]["code"] in indices:
                    pixels|=masks.decode(_rle(ann["segmentation"],w,h))
            actual=_read_mask(z,mask_path,w,h)
            require(actual.dtype==pixels.dtype and np.array_equal(actual,pixels)
                    and bool(pixels.any())==(truth=="VERIFIED_COMPLETE_MASK"),"RECIPE_READER_ANOMALY_PIXELS")
        else:require(len(paths)==1,"RECIPE_READER_UNVERIFIED_MASK")
        require(_same(target,expected),"RECIPE_READER_ANOMALY_FIELDS")
        return
    require(set(target)=={"objects"} and len(target["objects"])==len(objects) and len(paths)==1,
            "RECIPE_READER_OBJECT_TARGETS")
    for obj,ann,row in zip(objects,annotation,target["objects"]):
        expected={"objectId":obj["id"],"classIndex":indices[by_id[obj["categoryId"]]["code"]]}
        x,y,bw,bh=ann["bbox"]
        if profile=="OBJECT_DETECTION":
            expected["boxXYXY"]=[x,y,x+bw,y+bh]
        elif profile=="INSTANCE_SEGMENTATION":
            rle=_rle(ann["segmentation"],w,h)
            expected.update(maskRle={"size":list(rle["size"]),"counts":rle["counts"].decode("ascii")},
                            bboxXYWH=ann["bbox"],area=ann["area"])
            require(np.array_equal(masks.decode(_rle(row["maskRle"],w,h)),masks.decode(rle)),
                    "RECIPE_READER_INSTANCE_PIXELS")
        else:
            corners=row["cornersXY"]
            require(len(corners)==4 and all(len(p)==2 and all(type(v) in (float,int) for v in p)
                    and 0<=p[0]<=w and 0<=p[1]<=h for p in corners),
                    "RECIPE_READER_OBB_BOUNDS")
            poly=Polygon(corners)
            require(poly.is_valid and poly.area>0,"RECIPE_READER_OBB_POLYGON")
            if "maskRle" in obj:
                pixels=masks.decode(_rle(ann["segmentation"],w,h))
                # Process one row/column at a time along the shorter dimension.
                # No dense coordinate array for a large filled mask.
                transposed=h>w
                if transposed: pixels=pixels.T
                xx=[]
                for yy,line in enumerate(pixels):
                    occupied=np.flatnonzero(line)
                    if not len(occupied):continue
                    lo,hi=int(occupied[0]),int(occupied[-1])+1
                    points=[(lo,yy),(hi,yy),(lo,yy+1),(hi,yy+1)]
                    xx.extend((y,x) if transposed else (x,y) for x,y in points)
                hull=MultiPoint(xx).convex_hull
            else:hull=MultiPoint(obj["points"]).convex_hull
            reference=hull.minimum_rotated_rectangle
            require(poly.buffer(1e-7).covers(hull) and np.isclose(poly.area,reference.area,rtol=1e-9,atol=1e-7)
                    and all(abs(np.dot(np.subtract(corners[(j+1)%4],corners[j]),
                                       np.subtract(corners[(j+2)%4],corners[(j+1)%4])))<=1e-7*max(1,poly.area)
                            for j in range(4)),"RECIPE_READER_OBB_GEOMETRY")
            expected.update(cornersXY=corners,normalizedCorners=[v for x,y in corners for v in (x/w,y/h)])
        require(_same(row,expected),"RECIPE_READER_OBJECT_FIELDS")


def read(z, *, summary_raw=None, project=None, package_id=None):
    """Read a ZipFile from disk or memory, verify every item and return summary."""
    from .mock_dataset_export import MAX_EXPORT
    from .cv2d_dataset_export import VERSION,PROJECTION,SUMMARY,adapter_for
    infos=z.infolist();names=[i.filename for i in infos]
    require(len(names)==len(set(names)) and len(names)<=512
            and all(not i.is_dir() and i.compress_type==zipfile.ZIP_STORED and not i.flag_bits&1
                    and not {"",".",".."}&set(i.filename.split("/")) and "\\" not in i.filename
                    and (i.external_attr>>16&0o170000) in (0,0o100000) for i in infos)
            and sum(i.file_size for i in infos)<=MAX_EXPORT,"RECIPE_READER_INVENTORY")
    def raw(name):
        require(z.getinfo(name).file_size<=64*1024**2,"RECIPE_READER_METADATA_BUDGET")
        return z.read(name)
    def doc(name):
        data=raw(name);value=json_object(data)
        require(canonical(value)==data,"RECIPE_READER_CANONICAL_JSON")
        return value
    manifest=doc("manifest.json")
    require(set(manifest)=={"schemaVersion","packageId","projectId","packageType","createdAt","files"}
            and manifest["schemaVersion"]==VERSION and manifest["packageType"]=="DATASET_EXPORT"
            and (project is None or project==manifest["projectId"])
            and (package_id is None or package_id==manifest["packageId"]),"RECIPE_READER_VERSION_SCOPE")
    inventory={f["path"]:f for f in manifest["files"]}
    require(len(inventory)==len(manifest["files"]) and set(inventory)==set(names)-{"manifest.json","checksums.sha256"},
            "RECIPE_READER_MANIFEST")
    ledger={"manifest.json":digest(raw("manifest.json"))};metadata=0
    for path,f in inventory.items():
        require(set(f)=={"path","kind","sizeBytes","sha256"} and f["sizeBytes"]==z.getinfo(path).file_size,
                "RECIPE_READER_FILE")
        if f["kind"] not in ("CANONICAL_IMAGE","TARGET_MASK"):metadata+=f["sizeBytes"]
        with z.open(path) as stream:actual=hashlib.file_digest(stream,"sha256").hexdigest()
        require(actual==f["sha256"],"RECIPE_READER_DIGEST")
        ledger[path]=actual
    require(metadata<=64*1024**2 and raw("checksums.sha256")==
            "".join(f"{ledger[p]}  {p}\n" for p in sorted(ledger)).encode(),"RECIPE_READER_LEDGER")
    frozen=validate_frozen(doc("dataset-version.json"));tax_raw=raw("taxonomy.json");tax=json_object(tax_raw)
    require(frozen["projectId"]==manifest["projectId"] and frozen["taxonomySha256"]==digest(tax_raw)
            and frozen["createdAt"]==manifest["createdAt"],"RECIPE_READER_SNAPSHOT")
    if manifest["packageId"]!="dataset-"+ledger["dataset-version.json"]:
        from .dataset_summary import filenames
        filenames(frozen["projectId"],manifest["packageId"])
    elif summary_raw is not None:
        raise ValueError("RECIPE_READER_DUAL_PACKAGE_ID")
    d=Descriptor(frozen["projectId"],tax["taxonomyId"],tax["taxonomyVersion"],digest(tax_raw),len(tax_raw))
    parse_snapshot(d,tax_raw)
    policy_raw=raw("task-policy.json");policy=verify_policy(policy_raw,frozen["policySha256"],d,tax_raw)
    adapter=adapter_for(policy);map_raw=raw("class-mapping.json")
    mapping=verify_cv2d_mapping(map_raw,digest(map_raw),d,tax_raw,raw("dataset-version.json"),
                               ledger["dataset-version.json"],policy_raw,frozen["policySha256"],adapter)
    identity={"projectId":frozen["projectId"],"datasetId":frozen["datasetId"],"datasetVersion":frozen["version"],
              "datasetManifestSha256":ledger["dataset-version.json"],"policySha256":frozen["policySha256"],
              "mappingSha256":digest(map_raw),"taskProfile":frozen["taskProfile"],"adapter":adapter,
              "mode":"MOCK","qualification":"PREPARATION_ONLY","trainingEligible":False}
    role="TASK_GEOMETRY" if policy["taskProfile"] in ("OBJECT_DETECTION","INSTANCE_SEGMENTATION") else "SOURCE_GEOMETRY_ONLY"
    projection=doc("projection.json");rows=projection["items"]
    require(projection==dict(identity,schemaVersion=PROJECTION,cocoRole=role,items=rows)
            and len(rows)==len(frozen["items"]),"RECIPE_READER_PROJECTION")
    coco=doc("instances.json");by_id={c["categoryId"]:c for c in tax["categories"]}
    categories=[{"id":c["cocoId"],"name":c["name"],"supercategory":by_id[c["parentId"]]["name"] if c["parentId"] else "object"}
                for c in tax["categories"] if c["active"] and c["assignable"] and c["scope"] in ("INSTANCE","BOTH")]
    require(coco["categories"]==categories and len(coco["images"])==len(rows),"RECIPE_READER_COCO")
    expected_paths={"taxonomy.json","task-policy.json","class-mapping.json","dataset-version.json",
                    "instances.json","projection.json","dataset-summary.json","qc-report.json"}
    expected_kinds={p:("COCO" if p=="instances.json" else "QC_REPORT" if p=="qc-report.json" else "METADATA")
                    for p in expected_paths}
    expected_ann=[];strata={s:Counter() for s in SPLITS};fingerprints=[]
    for idx,(row,item,image) in enumerate(zip(rows,frozen["items"],coco["images"]),1):
        split=item["split"];stem=f"{idx:06d}"
        ip=f"{split}/images/{stem}.png";pp=f"provenance/{stem}.json"
        tp=f"{split}/targets/{stem}.json";mp=f"{split}/targets/{stem}.png"
        require(set(row)=={"datasetItem","evidenceSetSha256","evidenceSha256","status","image","provenance","artifacts"}
                and row["datasetItem"]==item and row["status"]=="INCLUDED" and row["image"]==inventory[ip]
                and row["provenance"]==inventory[pp] and inventory[ip]["sha256"]==item["imageSha256"],
                "RECIPE_READER_ITEM")
        paths=[f["path"] for f in row["artifacts"]]
        require(paths in ([tp],[tp,mp]) and all(f==inventory[f["path"]] for f in row["artifacts"]),
                "RECIPE_READER_TARGET_INVENTORY")
        expected_paths.update([ip,pp,*paths])
        expected_kinds.update({ip:"CANONICAL_IMAGE",pp:"METADATA",tp:"TARGET"})
        if mp in paths:expected_kinds[mp]="TARGET_MASK"
        proof=doc(pp);rev=proof["annotation"];meta=proof["submissionMetadata"];source=meta["source"]
        receipt=proof["receipt"];source_manifest=proof["submissionManifest"];bundle=proof["taskPolicies"]
        evidence=proof["taskEvidence"];claim=evidence["entries"][frozen["policySha256"]]
        require(set(proof)=={"datasetItem","receipt","annotation","submissionMetadata","taskPolicies","taskEvidence","submissionManifest"}
                and proof["datasetItem"]==item and item["receiptId"]==receipt["receiptId"]
                and receipt["status"]=="MOCK_ACCEPTED" and receipt["projectId"]==frozen["projectId"]
                and receipt["userId"]==item["userId"] and receipt["operationId"]==item["operationId"]
                and receipt["assetId"]==item["imageId"] and receipt["revision"]==item["annotationRevision"]
                and receipt["archiveSha256"]==item["archiveSha256"] and receipt["manifestDigest"]==item["manifestDigest"]
                and digest(canonical(source_manifest))==item["manifestDigest"]
                and rev["projectId"]==frozen["projectId"] and rev["userId"]==item["userId"]
                and rev["imageId"]==item["imageId"] and rev["annotationRevision"]==item["annotationRevision"]
                and rev["imageSha256"]==item["imageSha256"] and all(source[k]==item[k] for k in
                    ("sourceId","sourceVersion","sourceSha256","sourceOrigin","groupId"))
                and row["evidenceSetSha256"]==digest(canonical(evidence))
                and row["evidenceSha256"]==claim["evidenceSha256"]
                and canonical(bundle[frozen["policySha256"]])==policy_raw,"RECIPE_READER_PROVENANCE")
        pins={sha:canonical(p) for sha,p in bundle.items()}
        results=verify_evidence_set(canonical(evidence),row["evidenceSetSha256"],d,tax_raw,rev,pins)
        require(all(r["status"]=="CANDIDATE_READY" for r in results.values()),"RECIPE_READER_EVIDENCE")
        w,h=rev["width"],rev["height"]
        require(image=={"id":idx,"file_name":ip,"width":w,"height":h},"RECIPE_READER_IMAGE")
        with Image.open(io.BytesIO(z.read(ip))) as im:
            require(im.format=="PNG" and im.size==(w,h) and im.n_frames==1,"RECIPE_READER_IMAGE_PIXELS");im.load()
            gray=np.asarray(im.convert("L").resize((9,8),Image.Resampling.LANCZOS))
            bits=(gray[:,:-1]>gray[:,1:]).ravel()
            fingerprint=int.from_bytes(np.packbits(bits).tobytes(),"big")
        require(all(other_split==split or (other^fingerprint).bit_count()>5
                    for other_split,other in fingerprints),"RECIPE_READER_NEAR_DUPLICATE")
        fingerprints.append((split,fingerprint))
        original=[]
        for n,obj in enumerate(rev["objects"],1):
            seg=obj.get("maskRle",[[v for point in obj.get("points",[]) for v in point]])
            rle=_rle(seg,w,h)
            ann={"id":n,"image_id":1,"category_id":by_id[obj["categoryId"]]["cocoId"],"segmentation":seg,
                 "area":int(masks.area(rle)),"bbox":[float(v) for v in masks.toBbox(rle)],"iscrowd":0}
            original.append(ann)
            expected_ann.append(dict(ann,id=len(expected_ann)+1,image_id=idx))
        # Reconstruct source member hashes independently against the original
        # submission manifest; the original ZIP hash remains an authority pin.
        source_payload={"annotation.json":canonical(rev),"metadata.json":canonical(meta),
                        "task-policies.json":canonical(bundle),"task-evidence.json":canonical(evidence),
                        "taxonomy.json":tax_raw,"instances.coco.json":canonical({"images":[dict(image,id=1,file_name="images/canonical.png")],
                        "categories":categories,"annotations":original})}
        expected_files={p:{"sha256":digest(v),"size":len(v)} for p,v in source_payload.items()}
        expected_files["images/canonical.png"]={"sha256":item["imageSha256"],"size":inventory[ip]["sizeBytes"]}
        require(source_manifest["files"]==expected_files,"RECIPE_READER_SOURCE_MANIFEST")
        facts=claim["evidence"]["facts"]
        _check_target(z,doc(tp),policy,mapping,facts,rev,split,original,by_id,paths,mp)
        profile=policy["taskProfile"]
        if profile=="CLASSIFICATION":
            strata[split].update("class:"+k for k,v in facts["classStates"].items() if v=="POSITIVE")
        elif profile=="ANOMALY_DETECTION":strata[split].update(["condition:"+facts["conditionStatus"]])
        elif profile=="SEMANTIC_SEGMENTATION":
            details=results[frozen["policySha256"]]["details"]["classPixels"]
            strata[split].update({"pixel:"+by_id[k]["code"]:n for k,n in details.items() if n})
        else:strata[split].update(["object:"+by_id[o["categoryId"]]["code"] for o in rev["objects"]] or ["negative"])
    require(_same(coco["annotations"],expected_ann) and {s:dict(v) for s,v in strata.items()}==frozen["strata"],
            "RECIPE_READER_COCO_OR_STRATA")
    for split in SPLITS:
        path=split+"/instances.json";expected_paths.add(path);expected_kinds[path]="COCO"
        ims=[x for x in coco["images"] if x["file_name"].startswith(split+"/")];ids={x["id"] for x in ims}
        require(doc(path)=={"categories":categories,"images":[dict(x,file_name=x["file_name"].split("/",1)[1]) for x in ims],
                            "annotations":[a for a in expected_ann if a["image_id"] in ids]},"RECIPE_READER_SPLIT")
    require(set(inventory)==expected_paths and all(inventory[p]["kind"]==k for p,k in expected_kinds.items()),
            "RECIPE_READER_EXTRA_FILES_OR_KIND")
    counts={s:sum(i["split"]==s for i in frozen["items"]) for s in SPLITS}
    summary=dict(identity,schemaVersion=SUMMARY,packageId=manifest["packageId"],
                 projectionSha256=ledger["projection.json"],cocoRole=role,materialCounts=counts,
                 groupCounts=frozen["groupCounts"],strata=frozen["strata"],exclusions=frozen["excluded"],
                 limitations=["NO_TRAINING_ADMISSION","NEAR_DUPLICATE_SCREENING_ONLY","NO_CV2D_SARA_ADMISSION"])
    require(z.getinfo("dataset-summary.json").file_size<=4*1024**2 and _same(doc("dataset-summary.json"),summary) and (summary_raw is None or raw("dataset-summary.json")==summary_raw)
            and _same(doc("qc-report.json"),dict(summary,reviewedItems=len(rows))),"RECIPE_READER_SUMMARY")
    return summary


def validate(archive,summary,project,package_id):
    from .mock_dataset_export import MAX_EXPORT
    require(isinstance(archive,bytes) and 0<len(archive)<=MAX_EXPORT
            and isinstance(summary,bytes) and 0<len(summary)<=4*1024**2,"RECIPE_READER_SIZE")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        return read(z,summary_raw=summary,project=project,package_id=package_id)
