"""Candidate snapshot inventory checks, not independent receipt authority.

Use only frozen snapshot from existing registry. A coherent manifest is not
proof of current approval. D5 must recheck exact receipts and task evidence.
"""
from datetime import datetime
from .project_taxonomy import ID
from .training_class_mapping import require, SHA

SPLITS=("TRAIN","VAL","TEST")
ITEM_KEYS={"userId","operationId","receiptId","archiveSha256","manifestDigest",
           "imageId","imageSha256","annotationRevision","sourceId","sourceVersion",
           "sourceSha256","sourceOrigin","groupId","split","reviewer","reviewedAt"}


def _utc(value):
    if not isinstance(value,str): return False
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        return dt.utcoffset() is not None and dt.utcoffset().total_seconds()==0
    except ValueError:
        return False


def validate_snapshot_inventory(ds):
    require(isinstance(ds,dict) and set(ds)=={
        "schemaVersion","mode","projectId","datasetId","version","createdAt","createdBy",
        "taxonomySha256","splitPolicy","qualification","trainingEligible","groupCounts","items"},
        "CV2D_SNAPSHOT_FIELDS")
    require(ds["schemaVersion"]=="MOCK_DATASET_SNAPSHOT_1" and ds["mode"]=="MOCK"
            and ds["trainingEligible"] is False and ds["qualification"]=="PREPARATION_ONLY"
            and ds["splitPolicy"]=="EXPLICIT_PROJECT_SOURCE_SHA256_V1","CV2D_SNAPSHOT_POLICY")
    require(all(isinstance(ds[k],str) and ID.fullmatch(ds[k]) for k in
                ("projectId","datasetId","createdBy"))
            and type(ds["version"]) is int and ds["version"]>0
            and _utc(ds["createdAt"]) and isinstance(ds["taxonomySha256"],str)
            and SHA.fullmatch(ds["taxonomySha256"]),"CV2D_SNAPSHOT_IDENTITY")
    items=ds.get("items")
    require(isinstance(items,list) and 1<=len(items)<=100,"CV2D_SNAPSHOT_ITEMS")
    groups={};images={};sources={};assets=set();receipts=set();operations=set()
    for item in items:
        require(isinstance(item,dict) and set(item)==ITEM_KEYS,"CV2D_SNAPSHOT_ITEM_FIELDS")
        for k in ("userId","operationId","receiptId","imageId","sourceId","groupId","reviewer"):
            require(isinstance(item[k],str) and ID.fullmatch(item[k]),"CV2D_SNAPSHOT_ITEM_ID")
        for k in ("archiveSha256","manifestDigest","imageSha256","sourceSha256"):
            require(isinstance(item[k],str) and SHA.fullmatch(item[k]),"CV2D_SNAPSHOT_ITEM_DIGEST")
        require(type(item["annotationRevision"]) is int and item["annotationRevision"]>0
                and item["split"] in SPLITS and item["reviewer"]!=item["userId"],
                "CV2D_SNAPSHOT_ITEM_STATE")
        require(_utc(item["reviewedAt"])
                and item["sourceOrigin"] in ("LOCAL_IMAGE","SERVER_IMAGE","LOCAL_VIDEO","SERVER_VIDEO")
                and (type(item["sourceVersion"]) is int and item["sourceVersion"]>0
                     or isinstance(item["sourceVersion"],str) and bool(item["sourceVersion"])),
                "CV2D_SNAPSHOT_SOURCE")
        # Canonical archive/provenance/summary key is imageId within project.
        # Keep userId in receipt identity, never silently merge collisions.
        asset=item["imageId"]
        op=(item["userId"],item["operationId"])
        require(asset not in assets and item["receiptId"] not in receipts and op not in operations,
                "CV2D_SNAPSHOT_DUPLICATE")
        assets.add(asset);receipts.add(item["receiptId"]);operations.add(op)
        split=item["split"]
        require(groups.setdefault(item["groupId"],split)==split and
                images.setdefault(item["imageSha256"],split)==split and
                sources.setdefault(item["sourceSha256"],(item["groupId"],split))==(item["groupId"],split),
                "CV2D_SNAPSHOT_SPLIT_CONFLICT")
    counts={s:sum(v==s for v in groups.values()) for s in SPLITS}
    require(isinstance(ds.get("groupCounts"),dict) and
            all(type(v) is int for v in ds["groupCounts"].values()) and ds["groupCounts"]==counts,
            "CV2D_SNAPSHOT_GROUP_COUNTS")
    return counts


def anomaly_candidate_use(split,result):
    """Candidate routing only; never accepts arbitrary result as verified truth."""
    require(split in SPLITS and isinstance(result,dict)
            and result.get("reviewVerified") is False and result.get("trainingEligible") is False,
            "CV2D_CANDIDATE_ONLY")
    if result.get("status")!="CANDIDATE_READY":
        return "EXCLUDED"
    condition=result["details"]["conditionStatus"]
    if split=="TRAIN":
        return "NORMAL_FIT_CANDIDATE" if condition=="NORMAL" else "EXCLUDED"
    return "EVALUATION_CANDIDATE" if condition in ("NORMAL","ANOMALOUS") else "EXCLUDED"
