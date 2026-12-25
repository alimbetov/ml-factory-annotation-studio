"""Internal G2 recipe candidate. No publication or training admission."""
from .cv2d_dataset_contract import validate_snapshot_inventory, SPLITS
from .cv2d_keypoint_coco_candidate import project_keypoints_candidate
from .cv2d_task_policy import _revision
from .coco_import_preview import safe_name
from .training_class_mapping import canonical, digest, json_object, require


def build_keypoint_recipe_candidate(snapshot_raw,snapshot_sha,descriptor,taxonomy,records,policy_shas):
    """Build deterministic split COCO candidates from exact verified evidence.

    The existing MOCK snapshot is a routing inventory, not an approval receipt.
    A later publisher must recheck authority, CAS and revocation.
    """
    require(type(snapshot_raw) is bytes and digest(snapshot_raw)==snapshot_sha,"KEYPOINT_RECIPE_DIGEST")
    snapshot=json_object(snapshot_raw)
    require(canonical(snapshot)==snapshot_raw,"KEYPOINT_RECIPE_CANONICAL")
    validate_snapshot_inventory(snapshot)
    require(snapshot["projectId"]==descriptor.project_id and snapshot["taxonomySha256"]==descriptor.sha256,
            "KEYPOINT_RECIPE_SCOPE")
    require(type(records) is dict and set(records)=={i["imageId"] for i in snapshot["items"]},
            "KEYPOINT_RECIPE_COVERAGE")
    require(type(policy_shas) is set and bool(policy_shas),"KEYPOINT_RECIPE_POLICIES")
    splits={s:{"images":[],"categories":[],"annotations":[]} for s in SPLITS}
    schema_sha=None
    category_id=None
    seen_policies=set()
    receipts=[]
    category_table=None
    qc={s:{"VISIBLE":0,"OCCLUDED_LABELED":0,"NOT_LABELED":0,"NOT_APPLICABLE":0} for s in SPLITS}
    next_annotation=1
    for image_num,item in enumerate(sorted(snapshot["items"],key=lambda i:i["imageId"]),1):
        rec=records[item["imageId"]]
        require(type(rec) is dict and set(rec)=={"revision","evidence","evidence_sha","pins",
                "policy_sha","geometry_intent","iste_ancestor"},"KEYPOINT_RECIPE_RECORD")
        revision=rec["revision"]
        require((revision["projectId"],revision["userId"],revision["imageId"],
                 revision["annotationRevision"],revision["imageSha256"],revision["sourceSha256"],
                 revision["groupId"],revision["taxonomySha256"])==
                (snapshot["projectId"],item["userId"],item["imageId"],item["annotationRevision"],
                 item["imageSha256"],item["sourceSha256"],item["groupId"],snapshot["taxonomySha256"]),
                "KEYPOINT_RECIPE_REVISION")
        policy_sha=rec["policy_sha"]
        require(policy_sha in policy_shas and policy_sha in rec["pins"],"KEYPOINT_RECIPE_POLICY")
        policy=json_object(rec["pins"][policy_sha])
        require(policy["taskProfile"]=="KEYPOINT_DETECTION","KEYPOINT_RECIPE_POLICY")
        seen_policies.add(policy_sha)
        _,cats,objects,_,_=_revision(descriptor,taxonomy,revision)
        definitions=policy["landmarkDefinitions"]
        # R1 has no implicit cross-class remapping. Require the same complete
        # pinned definition, not merely equal K or similar display names.
        for definition in definitions.values():
            signature=digest(canonical(definition))
            if schema_sha is None: schema_sha=signature
            require(signature==schema_sha,"KEYPOINT_RECIPE_SCHEMA_MISMATCH")
        selected={k:c for k,c in cats.items() if c["code"] in definitions}
        require(len(selected)==1,"KEYPOINT_RECIPE_SCHEMA_MISMATCH")
        cat=next(iter(selected.values()))
        if category_id is None: category_id=cat["cocoId"]
        require(category_id==cat["cocoId"],"KEYPOINT_RECIPE_SCHEMA_MISMATCH")
        ids=sorted(o["id"] for o in objects if o["categoryId"] in selected)
        annotation_ids={key:next_annotation+i for i,key in enumerate(ids)}
        next_annotation+=len(ids)
        projection=project_keypoints_candidate(rec["evidence"],rec["evidence_sha"],descriptor,taxonomy,
            revision,rec["pins"],policy_sha,image_id=image_num,
            file_name=safe_name("images/"+item["imageId"]+".png"),
            category_ids={k:category_id for k in selected},annotation_ids=annotation_ids,
            geometry_intent=rec["geometry_intent"],iste_ancestor=rec["iste_ancestor"])
        projected=projection["coco"]
        counts=qc[item["split"]]
        for ann in projected["annotations"]:
            visibility=ann["keypoints"][2::3]
            counts["VISIBLE"]+=visibility.count(2);counts["OCCLUDED_LABELED"]+=visibility.count(1)
        for loss in projection["source"]["instances"].values():
            for state in loss["unlocatedStates"].values():counts[state]+=1
        split=splits[item["split"]]
        if category_table is None: category_table=projected["categories"]
        require(category_table==projected["categories"],"KEYPOINT_RECIPE_SCHEMA_MISMATCH")
        split["images"].extend(projected["images"])
        split["annotations"].extend(projected["annotations"])
        receipts.append({"imageId":item["imageId"],"imageSha256":item["imageSha256"],
            "receiptId":item["receiptId"],"evidenceSha256":rec["evidence_sha"],
            "policySha256":policy_sha,"split":item["split"]})
    require(seen_policies==policy_shas,"KEYPOINT_RECIPE_POLICIES")
    # Empty splits still use the frozen category vocabulary.
    for split in splits.values():split["categories"]=category_table
    artifacts={s:canonical(splits[s]) for s in SPLITS}
    manifest={"scope":"CANDIDATE_ONLY","trainingEligible":False,"snapshotSha256":snapshot_sha,
              "definitionSha256":schema_sha,"policySha256":sorted(seen_policies),
              "items":receipts,"cocoSha256":{s:digest(b) for s,b in artifacts.items()},
              "qcBySplit":{s:{str(category_id):qc[s]} for s in SPLITS},"facialAttributesExported":False}
    return {"cocoBytes":artifacts,"manifest":manifest,"candidateSha256":digest(canonical(manifest))}
