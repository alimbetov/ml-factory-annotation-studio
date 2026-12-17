"""CV2D recipe candidate on the existing MOCK registry. No training authorization.

Collection is a read-only projection of independent approvals, not a persisted
TRAIN split. Freeze is the only place where existing group/image locks are written.
"""
import hashlib
import io
import json
import warnings
from PIL import Image
from collections import Counter,defaultdict
from .db import transaction,utc_now
from .images import digest, MAX_PIXELS, ImageImportError
from .training_class_mapping import canonical,require,SHA
from .mock_catalog import MockSession
from .project_taxonomy import TaxonomyAuthority,parse_snapshot
from .cv2d_policy_authority import verify_pins
from .cv2d_task_policy import verify_policy,build_evidence
from .cv2d_dataset_contract import validate_snapshot_inventory
from . import cv2d_submission as wire

SPLITS=("TRAIN","VAL","TEST")
VERSION="CV2D_SPLIT_RECIPE_1"
SNAPSHOT="MOCK_CV2D_RECIPE_SNAPSHOT_1"
LIMIT=100
# Existing independent leakage audit threshold; provisional screening only.
# No automatic confirmation, split merge or training authorization.
NEAR_DUPLICATE_THRESHOLD=5


def perceptual_hash(png: bytes) -> int:
    """64-bit dHash for candidate screening, never a semantic identity.

    Match the existing independent dataset leakage audit's grayscale,
    LANCZOS 9x8 and strict adjacent-pixel comparison. Keep that independent
    reader separate from the runtime; parity is tested against it.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(png)) as image:
                if (image.format != "PNG" or image.n_frames != 1
                        or not 0 < image.width * image.height <= MAX_PIXELS):
                    raise ImageImportError("Invalid canonical image for dHash")
                pixels=list(image.convert("L").resize((9,8),Image.Resampling.LANCZOS).getdata())
        value=0
        for y in range(8):
            for x in range(8):
                value=(value<<1)|int(pixels[y*9+x]>pixels[y*9+x+1])
        return value
    except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageImportError("Invalid canonical image for dHash") from exc


def recipe(train=100,val=0,test=0,seed=42):
    ratios=dict(zip(SPLITS,(train,val,test)))
    require(all(type(v) is int and 0<=v<=100 for v in ratios.values()) and sum(ratios.values())==100 and train>0,"RECIPE_RATIO")
    require(type(seed) is int and 0<=seed<=2**32-1,"RECIPE_SEED")
    return {"schemaVersion":VERSION,"ratios":ratios,"seed":seed,"algorithm":"GROUP_GREEDY_STRATIFIED_V1"}

def validate_recipe(value):
    require(isinstance(value,dict) and set(value)=={"schemaVersion","ratios","seed","algorithm"}
            and isinstance(value["ratios"],dict) and set(value["ratios"])==set(SPLITS),"RECIPE_FIELDS")
    require(value==recipe(*(value["ratios"][s] for s in SPLITS),seed=value["seed"]),"RECIPE_CONTRACT")
    return value

def policies(registry,reviewer):
    project=registry.review._project(reviewer)
    with transaction(registry.authority.db) as db:
        active=TaxonomyAuthority.current_row(db,project)
        d,t=TaxonomyAuthority._verified(db,project,active["sha"])
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cv2d_policy_current'").fetchone():return []
        rows=db.execute("""SELECT v.sha,v.payload FROM cv2d_policy_current c JOIN cv2d_policy_versions v
            ON c.project=v.project AND c.sha=v.sha WHERE c.project=? AND v.taxonomy_sha=? ORDER BY c.profile,c.domain""",
            (project,d.sha256)).fetchall()
        return [(r["sha"],verify_policy(r["payload"],r["sha"],d,t)) for r in rows]

def _universe(db,project):
    return [(r["user_id"],r["operation_id"]) for r in db.execute("""SELECT user_id,operation_id FROM semantic_review_decisions
        WHERE project=? AND decision='APPROVED' ORDER BY user_id,operation_id""",(project,))]

def _check(registry,db,project,user,operation,receipt,info,source):
    decision=registry._assert_current_approved(db,project,user,operation,receipt)
    require(decision["reviewer"]!=user,"RECIPE_SELF_REVIEW")
    wire.assert_current(db,registry.authority,MockSession(user,project),info)
    group=db.execute("SELECT group_id FROM authority_source_groups WHERE project=? AND source_sha=?",
                     (project,source["sourceSha256"])).fetchone()
    require(group is not None and group["group_id"]==source["groupId"],"RECIPE_GROUP_AUTHORITY")
    return decision

def _vector(policy,rev,facts,result,snapshot):
    profile=policy["taskProfile"]
    codes={c["categoryId"]:c["code"] for c in snapshot["categories"]}
    vector=Counter()
    if profile=="CLASSIFICATION":
        vector.update("class:"+k for k,v in facts["classStates"].items() if v=="POSITIVE")
    elif profile=="SEMANTIC_SEGMENTATION":
        for key,n in result["details"]["classPixels"].items():
            if n:vector["pixel:"+codes[key]]=n
    elif profile=="ANOMALY_DETECTION":
        vector["condition:"+facts["conditionStatus"]]=1
    else:
        vector.update("object:"+codes[o["categoryId"]] for o in rev["objects"])
        if not rev["objects"]:vector["negative"]=1
    return dict(vector)

def _pool(registry,reviewer,policy_sha,checkpoint):
    require(isinstance(policy_sha,str) and SHA.fullmatch(policy_sha),"RECIPE_POLICY_SHA")
    project=registry.review._project(reviewer)
    active=dict(policies(registry,reviewer));require(policy_sha in active,"RECIPE_POLICY_NOT_CURRENT")
    policy=active[policy_sha]
    with transaction(registry.authority.db) as db:universe=_universe(db,project)
    require(len(universe)<=LIMIT,"RECIPE_POOL_LIMIT_100")
    rows=[];excluded=[];checked=[]
    for user,operation in universe:
        checkpoint()
        try:
            if not registry.review.package_is_cv2d(reviewer,user,operation):
                excluded.append({"userId":user,"operationId":operation,"reason":"LEGACY_CONTRACT"});continue
            receipt,raw=registry.review.preview(reviewer,user,operation,cv2d=True)
            info=wire.validate(raw,registry.authority.replay_session(user,project),registry.authority)
            payload=wire._read(raw);rev=json.loads(payload["annotation.json"]);source=json.loads(payload["metadata.json"])["source"]
            bundle=json.loads(payload["task-policies.json"])
            with transaction(registry.authority.db) as db:
                decision=_check(registry,db,project,user,operation,receipt,info,source)
            if policy_sha not in bundle:
                excluded.append({"userId":user,"operationId":operation,"reason":"POLICY_NOT_IN_REVIEWED_SET"});continue
            d,t=TaxonomyAuthority(registry.authority).historical(registry.authority.replay_session(user,project),info["taxonomySha256"])
            facts=json.loads(payload["task-evidence.json"])["entries"][policy_sha]["evidence"]["facts"]
            _,result=build_evidence(d,t,canonical(bundle[policy_sha]),policy_sha,rev,facts)
            require(result["status"]=="CANDIDATE_READY","RECIPE_TASK_BLOCKED")
            item={"userId":user,"operationId":operation,"receiptId":receipt["receiptId"],
                  "archiveSha256":info["archiveSha256"],"manifestDigest":info["manifestDigest"],
                  "imageId":rev["imageId"],"imageSha256":rev["imageSha256"],"annotationRevision":info["revision"],
                  "sourceId":source["sourceId"],"sourceVersion":source["sourceVersion"],"sourceSha256":source["sourceSha256"],
                  "sourceOrigin":source["sourceOrigin"],"groupId":source["groupId"],"split":"TRAIN",
                  "reviewer":decision["reviewer"],"reviewedAt":decision["decided_at"]}
            vector=_vector(policy,rev,facts,result,parse_snapshot(d,t))
            train_allowed=policy["taskProfile"]!="ANOMALY_DETECTION" or facts["conditionStatus"]=="NORMAL"
        except (ValueError,PermissionError) as exc:
            # No silent conversion to a negative; invalid/superseded material stays excluded.
            excluded.append({"userId":user,"operationId":operation,"reason":str(exc)})
            continue
        # Do not silently exclude a verified candidate if screening fails.
        # Only the hash is kept in memory, not another copy of the image.
        checkpoint()
        png=payload["images/canonical.png"]
        require(digest(png)==item["imageSha256"],"RECIPE_SCREENING_IMAGE_DIGEST")
        fingerprint=perceptual_hash(png)
        rows.append({"item":item,"strata":vector,"trainAllowed":train_allowed,"dhash":fingerprint})
        checked.append((user,operation,receipt,info,source))
    require(len({r["item"]["imageId"] for r in rows})==len(rows),"RECIPE_DUPLICATE_IMAGE_ID")
    return policy,rows,excluded,universe,checked

def allocate(rows,value,group_locks=None,image_locks=None):
    """Deterministic connected components, then greedy normalized deficit score.

    Ratios target material count, not a guarantee. Class counts/pixel counts
    are normalized by their totals. Exact duplicates join distinct source groups.
    """
    validate_recipe(value)
    group_locks=group_locks or {};image_locks=image_locks or {}
    require(rows,"RECIPE_EMPTY_POOL")
    if value["ratios"]=={"TRAIN":100,"VAL":0,"TEST":0}:
        return {r["item"]["groupId"]:"TRAIN" for r in rows}
    groups={r["item"]["groupId"] for r in rows};parent={g:g for g in groups}
    def root(g):
        while parent[g]!=g:
            parent[g]=parent[parent[g]];g=parent[g]
        return g
    def join(a,b):
        a,b=sorted((root(a),root(b)));parent[b]=a
    hashes={};sources={}
    for r in rows:
        i=r["item"];g=i["groupId"]
        join(g,hashes.setdefault(i["imageSha256"],g));join(g,sources.setdefault(i["sourceSha256"],g))
    components=defaultdict(list)
    for r in rows:components[root(r["item"]["groupId"])].append(r)
    targets={s:value["ratios"][s]/100 for s in SPLITS}
    total=Counter({"materials":len(rows)})
    for r in rows:total.update(r["strata"])
    counts={s:Counter() for s in SPLITS};assign={};pending=[]
    def add(rs,split,weight):
        for r in rs:assign[r["item"]["groupId"]]=split
        counts[split].update(weight)
    for component,rs in sorted(components.items()):
        weight=Counter({"materials":len(rs)});fixed=set();allowed={s for s in SPLITS if targets[s]>0}
        for r in rs:
            i=r["item"];weight.update(r["strata"])
            if not r["trainAllowed"]:allowed.discard("TRAIN")
            for lock in (group_locks.get(i["groupId"]),image_locks.get(i["imageSha256"])):
                if lock is not None:fixed.add(lock)
        require(len(fixed)<=1,"RECIPE_CROSS_VERSION_COMPONENT_CONFLICT")
        if fixed:allowed&=fixed
        require(allowed,"RECIPE_NO_ALLOWED_SPLIT")
        if fixed:add(rs,next(iter(fixed)),weight)
        else:pending.append((component,rs,weight,allowed))
    def tie(component,split=""):
        return digest(canonical([value["seed"],component,split]))
    pending.sort(key=lambda x:(-len(x[1]),tie(x[0])))
    for component,rs,weight,allowed in pending:
        def cost(split):
            # Change of squared normalized error, count + equally weighted class strata.
            delta=0.
            for key,n in weight.items():
                before=counts[split][key]/total[key]-targets[split]
                after=(counts[split][key]+n)/total[key]-targets[split]
                delta+=(after*after-before*before)*(1 if key=="materials" else 1/max(1,len(total)-1))
            return delta,tie(component,split)
        add(rs,min(allowed,key=cost),weight)
    return assign

def _near_duplicate_warnings(rows,items,checkpoint):
    """Unresolved cross-split candidates block the whole proposed snapshot.

    Same-split matches are not leakage. No automatic grouping, dropping of
    items, threshold tuning or claim of independent review.
    """
    pairs=sorted(zip(rows,items),key=lambda pair:pair[1]["imageId"])
    warnings=[]
    for index,(a,first) in enumerate(pairs):
        checkpoint()
        for b,second in pairs[index+1:]:
            if first["split"]==second["split"]:
                continue
            distance=(a["dhash"]^b["dhash"]).bit_count()
            if distance<=NEAR_DUPLICATE_THRESHOLD:
                warnings.append(f'NEAR_DUPLICATE_REVIEW_REQUIRED:{first["imageId"]}:{first["split"]}:'
                                f'{second["imageId"]}:{second["split"]}:distance={distance}')
    return warnings


def _previous_state(registry,db,project,dataset_id,policy_sha,checkpoint=lambda:None):
    """Verify every retained version and exact union of immutable split locks.

    No history rewrite or automatic lock repair. Keep one decoded snapshot at
    a time; the existing lock maps bound the expected assignment inventory.
    """
    groups=dict(db.execute("SELECT group_id,split FROM mock_dataset_group_splits WHERE project=? AND dataset_id=?",(project,dataset_id)).fetchall())
    images=dict(db.execute("SELECT image_sha,split FROM mock_dataset_image_splits WHERE project=? AND dataset_id=?",(project,dataset_id)).fetchall())
    seen_groups=set();seen_images=set()
    previous=0;chain=hashlib.sha256()
    for version, in db.execute("SELECT version FROM mock_dataset_versions WHERE project=? AND dataset_id=? ORDER BY version",
                               (project,dataset_id)):
        checkpoint()
        require(type(version) is int and version==previous+1,"RECIPE_HISTORY_VERSION_GAP")
        saved=registry._read_snapshot(db,project,dataset_id,version)
        old=saved["manifest"]
        require(old["schemaVersion"]==SNAPSHOT and old["policySha256"]==policy_sha,"RECIPE_DATASET_CONTRACT_OR_POLICY_CONFLICT")
        for item in old["items"]:
            require(groups.get(item["groupId"])==item["split"] and images.get(item["imageSha256"])==item["split"],
                    "RECIPE_PREVIOUS_SPLIT_LOCK_MISMATCH")
            seen_groups.add(item["groupId"]);seen_images.add(item["imageSha256"])
        chain.update(canonical([version,saved["manifestSha256"]]))
        previous=version
    require(seen_groups==set(groups) and seen_images==set(images),"RECIPE_ORPHAN_SPLIT_LOCKS")
    return previous,chain.hexdigest(),groups,images

def _prepare(registry,reviewer,dataset_id,value,policy_sha,checkpoint):
    registry._identity(dataset_id);validate_recipe(value)
    project=registry.review._project(reviewer)
    policy,rows,excluded,universe,checked=_pool(registry,reviewer,policy_sha,checkpoint)
    with transaction(registry.authority.db) as db:
        state=_previous_state(registry,db,project,dataset_id,policy_sha,checkpoint)
        previous,_,group_locks,image_locks=state
    collection=value["ratios"]=={"TRAIN":100,"VAL":0,"TEST":0}
    assignment=allocate(rows,value,group_locks,image_locks) if rows else {}
    items=[dict(r["item"],split=assignment[r["item"]["groupId"]]) for r in rows]
    counts={s:sum(i["split"]==s for i in items) for s in SPLITS}
    strata={s:dict(sum((Counter(r["strata"]) for r,i in zip(rows,items) if i["split"]==s),Counter())) for s in SPLITS}
    warnings=["EMPTY_REQUESTED_SPLIT:"+s for s in SPLITS if value["ratios"][s]>0 and counts[s]==0]
    if not collection:
        warnings.extend(_near_duplicate_warnings(rows,items,checkpoint))
    report={"schemaVersion":"CV2D_RECIPE_PLAN_1","projectId":project,"datasetId":dataset_id,"expectedVersion":previous,
            "policySha256":policy_sha,"taxonomySha256":policy["taxonomySha256"],"taskProfile":policy["taskProfile"],
            "recipe":value,"collectionOnly":collection,"poolCount":len(rows),"items":items,"excluded":excluded,
            "counts":counts,"strata":strata,"warnings":warnings,"trainingEligible":False}
    report["planSha256"]=digest(canonical(report))
    return report,universe,checked,state

def preview(registry,reviewer,dataset_id,value,policy_sha,*,checkpoint=lambda:None):
    return _prepare(registry,reviewer,dataset_id,value,policy_sha,checkpoint)[0]

def freeze(registry,reviewer,dataset_id,value,policy_sha,expected_plan_sha,*,checkpoint=lambda:None,before_commit=lambda:None):
    plan,universe,checked,state=_prepare(registry,reviewer,dataset_id,value,policy_sha,checkpoint)
    require(plan["planSha256"]==expected_plan_sha,"RECIPE_STALE_PREVIEW")
    require(not any(w.startswith("NEAR_DUPLICATE_REVIEW_REQUIRED:") for w in plan["warnings"]),
            "RECIPE_NEAR_DUPLICATE_REVIEW_REQUIRED")
    require(not plan["collectionOnly"] and plan["items"] and not plan["warnings"],"RECIPE_COLLECTION_OR_EMPTY_SPLIT")
    project=plan["projectId"];previous=plan["expectedVersion"]
    groups={i["groupId"]:i["split"] for i in plan["items"]}
    manifest={"schemaVersion":"MOCK_DATASET_SNAPSHOT_1","mode":"MOCK","projectId":project,"datasetId":dataset_id,
              "version":previous+1,"createdAt":utc_now(),"createdBy":reviewer,"taxonomySha256":plan["taxonomySha256"],
              "splitPolicy":"EXPLICIT_PROJECT_SOURCE_SHA256_V1","qualification":"PREPARATION_ONLY","trainingEligible":False,
              "groupCounts":{s:sum(v==s for v in groups.values()) for s in SPLITS},"items":plan["items"]}
    validate_snapshot_inventory(manifest)
    manifest.update(schemaVersion=SNAPSHOT,policySha256=policy_sha,recipe=value,planSha256=expected_plan_sha,
                    taskProfile=plan["taskProfile"],excluded=plan["excluded"],strata=plan["strata"])
    validate_frozen(manifest)
    raw=canonical(manifest);sha=digest(raw)
    with transaction(registry.authority.db,write=True) as db:
        require(_previous_state(registry,db,project,dataset_id,policy_sha,checkpoint)==state
                and _universe(db,project)==universe,"RECIPE_STALE_AUTHORITY")
        for user,operation,receipt,info,source in checked:
            checkpoint();_check(registry,db,project,user,operation,receipt,info,source)
        for item in manifest["items"]:
            registry._lock_split(db,"mock_dataset_group_splits","group_id",project,dataset_id,item["groupId"],item["split"])
            registry._lock_split(db,"mock_dataset_image_splits","image_sha",project,dataset_id,item["imageSha256"],item["split"])
        before_commit()
        db.execute("INSERT INTO mock_dataset_versions VALUES (?,?,?,?,?)",(project,dataset_id,previous+1,raw,sha))
    return {"manifest":manifest,"manifestSha256":sha}


def validate_frozen(manifest):
    """Read-side strict candidate envelope; recompute the exact preview digest."""
    extra={"policySha256","recipe","planSha256","taskProfile","excluded","strata"}
    require(isinstance(manifest,dict) and manifest.get("schemaVersion")==SNAPSHOT
            and extra<=set(manifest),"RECIPE_SNAPSHOT_FIELDS")
    base={k:v for k,v in manifest.items() if k not in extra}
    base["schemaVersion"]="MOCK_DATASET_SNAPSHOT_1"
    validate_snapshot_inventory(base)
    value=validate_recipe(manifest["recipe"])
    require(value["ratios"]!={"TRAIN":100,"VAL":0,"TEST":0},"RECIPE_COLLECTION_SNAPSHOT")
    from .cv2d_task_policy import PROFILES
    require(manifest["taskProfile"] in PROFILES and isinstance(manifest["policySha256"],str)
            and SHA.fullmatch(manifest["policySha256"]) and isinstance(manifest["planSha256"],str)
            and SHA.fullmatch(manifest["planSha256"]),"RECIPE_SNAPSHOT_POLICY")
    require(isinstance(manifest["excluded"],list) and all(isinstance(e,dict) and set(e)=={"userId","operationId","reason"}
            and all(isinstance(v,str) for v in e.values()) for e in manifest["excluded"]),"RECIPE_EXCLUSIONS")
    strata=manifest["strata"]
    require(isinstance(strata,dict) and set(strata)==set(SPLITS) and all(isinstance(v,dict) and
            all(isinstance(k,str) and type(n) is int and n>0 for k,n in v.items()) for v in strata.values()),"RECIPE_STRATA")
    items=manifest["items"]
    counts={s:sum(i["split"]==s for i in items) for s in SPLITS}
    require(all(bool(counts[s])==bool(value["ratios"][s]) for s in SPLITS),"RECIPE_EMPTY_OR_UNREQUESTED_SPLIT")
    plan={"schemaVersion":"CV2D_RECIPE_PLAN_1","projectId":manifest["projectId"],"datasetId":manifest["datasetId"],
          "expectedVersion":manifest["version"]-1,"policySha256":manifest["policySha256"],
          "taxonomySha256":manifest["taxonomySha256"],"taskProfile":manifest["taskProfile"],
          "recipe":value,"collectionOnly":False,"poolCount":len(items),"items":items,"excluded":manifest["excluded"],
          "counts":counts,"strata":strata,"warnings":[],"trainingEligible":False}
    require(digest(canonical(plan))==manifest["planSha256"],"RECIPE_SNAPSHOT_PLAN_DIGEST")
    return manifest
