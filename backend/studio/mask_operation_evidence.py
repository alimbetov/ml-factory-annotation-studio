"""Immutable local revision evidence for a single reviewed mask operation.
Replay at save; retain original input revision and intermediate results separately.
"""
import io
import json
from PIL import Image
import numpy as np
from pycocotools import mask as cm
from .geometry import coco_stats,mask_from_array,validate_objects
from .images import digest
from .db import utc_now
from .ai_provenance import encoded


def record(db,asset,revision,old,final,event):
    if not isinstance(event,dict) or set(event)!={"operation","parameters","sourceId","outputs"}:
        raise ValueError("Invalid postprocess event")
    w,h=asset["width"],asset["height"]
    source=old.get(event["sourceId"])
    if source is None:raise ValueError("Operation must start from saved object")
    original=cm.decode(coco_stats(source,w,h)["rle"])
    operation=event["operation"];params=event["parameters"]
    if not isinstance(params,dict):raise ValueError("Invalid operation parameters")
    if operation=="SEPARATE":
        from .instance_separation import separate
        if set(params)!={"seeds"}:raise ValueError("Expected seeds")
        if digest(asset["canonical_blob"])!=asset["canonical_sha"]:raise ValueError("Canonical hash mismatch")
        with Image.open(io.BytesIO(asset["canonical_blob"])) as im:rgb=np.array(im.convert("RGB"))
        parts,report=separate(rgb,original,tuple(tuple(p) for p in params["seeds"]))
    else:
        from .mask_postprocessing import propose
        if set(params)!={"value"}:raise ValueError("Expected operation value")
        mask,report=propose(original,operation,params["value"]);parts=[mask]
    outputs=validate_objects(event["outputs"],w,h,{source["categoryId"]:source["categoryId"]})
    if len(outputs)!=len(parts):raise ValueError("Operation output count mismatch")
    for obj,part in zip(outputs,parts):
        if obj.get("geometryType")!="MASK" or obj["maskRle"]!=mask_from_array(part,w,h):
            raise ValueError("Operation result differs from deterministic replay")
    ids=[o["id"] for o in outputs]
    if operation=="SEPARATE":
        if any(i in old for i in ids) or source["id"] in {o["id"] for o in final}:
            raise ValueError("Split requires new instance IDs and source removal")
    elif ids!=[source["id"]]:raise ValueError("Mask operation changed object ID")
    by_id={o["id"]:o for o in final}
    if any(by_id.get(o["id"])!=o for o in outputs):
        raise ValueError("Save postprocess result before further editing affected objects")
    import cv2
    evidence={"schemaVersion":"LOCAL_MASK_OPERATION_1","assetId":asset["id"],
              "canonicalSha256":asset["canonical_sha"],"inputRevision":revision-1,
              "savedRevision":revision,"sourceId":source["id"],"sourceObjectSha256":digest(encoded(source)),
              "operation":operation,"parameters":params,"outputs":[{"id":o["id"],"sha256":digest(encoded(o))} for o in outputs],
              "report":report,"engine":"OpenCV "+cv2.__version__,"humanConfirmed":True,"recordedAt":utc_now()}
    raw=encoded(evidence)
    db.execute("INSERT INTO mask_operation_events VALUES (?,?,?,?)",(asset["id"],revision,raw.decode("utf-8"),digest(raw)))


def read(db,identifier,revision):
    result=[]
    for event in db.execute("SELECT * FROM mask_operation_events WHERE asset_id=? AND revision<=? ORDER BY revision",(identifier,revision)):
        raw=event["evidence_json"].encode("utf-8")
        if digest(raw)!=event["evidence_sha"]:raise ValueError("Mask operation evidence checksum mismatch")
        e=json.loads(raw)
        if (e["assetId"],e["savedRevision"],e["inputRevision"])!=(identifier,event["revision"],event["revision"]-1):
            raise ValueError("Mask operation evidence identity mismatch")
        for n,key,expected in [(e["inputRevision"],e["sourceId"],e["sourceObjectSha256"])]+[(e["savedRevision"],o["id"],o["sha256"]) for o in e["outputs"]]:
            row=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",(identifier,n)).fetchone()
            objs=[o for o in json.loads(row[0]) if o["id"]==key] if row else []
            if len(objs)!=1 or digest(encoded(objs[0]))!=expected:raise ValueError("Mask operation geometry mismatch")
        result.append(e)
    return result
