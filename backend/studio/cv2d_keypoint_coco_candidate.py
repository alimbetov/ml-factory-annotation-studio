"""Internal G2 Keypoints COCO projection candidate.

This value is not a publication receipt or a training admission. Callers must
supply explicit COCO IDs. The source evidence is independently rebuilt first.
"""
from __future__ import annotations

from .cv2d_keypoint_policy import PROFILE, _verify_keypoint_evidence_set
from .cv2d_task_policy import _revision
from .geometry import coco_stats
from .training_class_mapping import json_object, require


def _ids(mapping, keys, error):
    require(type(mapping) is dict and set(mapping) == set(keys)
            and all(type(v) is int and v > 0 for v in mapping.values())
            and len(set(mapping.values())) == len(mapping), error)


def project_keypoints_candidate(raw, sha, descriptor, taxonomy_raw, revision,
                                pinned_policies, policy_sha, *, image_id,
                                file_name, category_ids, annotation_ids,
                                geometry_intent=None, iste_ancestor=None):
    """Return a COCO fragment and loss evidence after exact source validation.

    No files are written and no approval is inferred. Category IDs are keyed
    by taxonomy category ID, annotation IDs by source instance ID.
    """
    require(type(image_id) is int and image_id > 0, "KEYPOINT_COCO_IMAGE_ID")
    require(isinstance(file_name, str) and bool(file_name.strip())
            and chr(0) not in file_name, "KEYPOINT_COCO_FILE_NAME")
    results, context = _verify_keypoint_evidence_set(
        raw, sha, descriptor, taxonomy_raw, revision, pinned_policies,
        geometry_intent=geometry_intent, iste_ancestor=iste_ancestor)
    require(policy_sha in pinned_policies, "KEYPOINT_COCO_POLICY")
    policy = json_object(pinned_policies[policy_sha])
    require(policy["taskProfile"] == PROFILE, "KEYPOINT_COCO_POLICY")
    require(results[policy_sha]["status"] == "CANDIDATE_READY", "KEYPOINT_COCO_BLOCKED")
    _, categories, objects, _, _ = _revision(descriptor, taxonomy_raw, revision)
    definitions = policy["landmarkDefinitions"]
    selected = {key: cat for key, cat in categories.items() if cat["code"] in definitions}
    require(len(selected) == len(definitions), "KEYPOINT_COCO_CATEGORY_SCOPE")
    _ids(category_ids, selected, "KEYPOINT_COCO_CATEGORY_IDS")
    scoped = [obj for obj in objects if obj["categoryId"] in selected]
    _ids(annotation_ids, (obj["id"] for obj in scoped), "KEYPOINT_COCO_ANNOTATION_IDS")
    rows = {row["instanceId"]: row for row in json_object(raw)["landmarkContent"]["instances"]}
    coco_categories = []
    for key in sorted(selected, key=category_ids.__getitem__):
        cat = selected[key]
        schema = definitions[cat["code"]]
        slots = schema["slots"]
        index = {slot["id"]: i + 1 for i, slot in enumerate(slots)}
        coco_categories.append({"id": category_ids[key], "name": cat["name"],
                                "keypoints": [slot["name"] for slot in slots],
                                "skeleton": [[index[a], index[b]] for a, b in schema["edges"]]})
    annotations, losses = [], {}
    for obj in sorted(scoped, key=lambda o: annotation_ids[o["id"]]):
        key = obj["id"]
        binding = context["bindings"][key]
        row = rows[key]
        if binding.region_role == "BBOX_SUPPORT_ONLY":
            bbox = list(binding.bbox)
            area = bbox[2] * bbox[3]
            segmentation = []
        else:
            require(binding.region_role == "TRUE_SEGMENTATION", "KEYPOINT_COCO_REGION")
            stats = coco_stats(obj, revision["width"], revision["height"])
            bbox, area, segmentation = stats["bbox"], stats["area"], stats["segmentation"]
            require(tuple(bbox) == binding.bbox, "KEYPOINT_COCO_MASK_BBOX")
        points, unlocated, count = [], {}, 0
        for point in row["points"]:
            state = point["state"]
            if state in ("VISIBLE", "OCCLUDED_LABELED"):
                points.extend([*point["xy"], 2 if state == "VISIBLE" else 1])
                count += 1
            else:
                require(state in ("NOT_LABELED", "NOT_APPLICABLE"), "KEYPOINT_COCO_VISIBILITY")
                points.extend([0, 0, 0])
                unlocated[point["id"]] = state
        annotations.append({"id": annotation_ids[key], "image_id": image_id,
                            "category_id": category_ids[obj["categoryId"]],
                            "keypoints": points, "num_keypoints": count, "bbox": bbox,
                            "area": area, "segmentation": segmentation, "iscrowd": 0})
        losses[key] = {"definitionSha256": binding.definition_sha256,
                       "regionRole": binding.region_role, "unlocatedStates": unlocated}
    return {
        "coco": {"images": [{"id": image_id, "file_name": file_name,
                             "width": revision["width"], "height": revision["height"]}],
                 "categories": coco_categories, "annotations": annotations},
        "source": {"evidenceSha256": sha, "policySha256": policy_sha,
                   "revisionContentSha256": json_object(raw)["revisionContentSha256"],
                   "instances": losses},
    }


def preview_keypoints_coco_candidate(*args, **kwargs):
    """Serialize the exact candidate bytes shown in a future preview."""
    from .training_class_mapping import canonical, digest

    projection = project_keypoints_candidate(*args, **kwargs)
    coco_bytes = canonical(projection["coco"])
    evidence = {"cocoSha256": digest(coco_bytes), "source": projection["source"]}
    return {"cocoBytes": coco_bytes, "evidence": evidence,
            "previewSha256": digest(canonical(evidence))}


def verify_keypoints_coco_preview(preview_sha, *args, **kwargs):
    """Rebuild against current inputs; reject stale or altered previews."""
    preview = preview_keypoints_coco_candidate(*args, **kwargs)
    require(preview["previewSha256"] == preview_sha, "KEYPOINT_COCO_PREVIEW_STALE")
    return preview["cocoBytes"]

def preview_keypoints_coco_union(raw, sha, descriptor, taxonomy_raw, revision, pinned_policies,
                                 *, policy_shas, image_id, file_name,
                                 geometry_intent=None, iste_ancestor=None):
    """One saved image, all selected exact policy targets, no duplicate annotations.

    Every requested policy has to pass the existing strict projector; an
    incomplete policy is not silently dropped. Different categories may
    have different K, but overlapping policy definitions must be identical.
    """
    from .training_class_mapping import canonical, digest
    require(type(policy_shas) is list and bool(policy_shas)
            and len(policy_shas)==len(set(policy_shas))
            and set(policy_shas)<=set(pinned_policies),"KEYPOINT_COCO_POLICY")
    _,cats,objects,_,_=_revision(descriptor,taxonomy_raw,revision)
    scopes={}
    for pin in sorted(policy_shas):
        policy=json_object(pinned_policies[pin])
        require(policy["taskProfile"]==PROFILE,"KEYPOINT_COCO_POLICY")
        scopes[pin]={key for key,cat in cats.items() if cat["code"] in policy["landmarkDefinitions"]}
    selected=set().union(*scopes.values())
    category_ids={key:i+1 for i,key in enumerate(sorted(selected))}
    annotation_ids={key:i+1 for i,key in enumerate(sorted(
        o["id"] for o in objects if o["categoryId"] in selected))}
    categories={};annotations={};instances={};sources={};images=None
    for pin,scope in scopes.items():
        projection=project_keypoints_candidate(raw,sha,descriptor,taxonomy_raw,revision,pinned_policies,pin,
            image_id=image_id,file_name=file_name,category_ids={k:category_ids[k] for k in scope},
            annotation_ids={o["id"]:annotation_ids[o["id"]] for o in objects if o["categoryId"] in scope},
            geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
        fragment=projection["coco"]
        require(images is None or images==fragment["images"],"KEYPOINT_COCO_UNION_IMAGE")
        images=fragment["images"]
        for items,target in ((fragment["categories"],categories),(fragment["annotations"],annotations)):
            for item in items:
                require(item["id"] not in target or target[item["id"]]==item,"KEYPOINT_COCO_UNION_CONFLICT")
                target[item["id"]]=item
        for identifier,loss in projection["source"]["instances"].items():
            require(identifier not in instances or instances[identifier]==loss,"KEYPOINT_COCO_UNION_CONFLICT")
            instances[identifier]=loss
        sources[pin]=projection["source"]
    coco=canonical({"images":images,"categories":[categories[k] for k in sorted(categories)],
                    "annotations":[annotations[k] for k in sorted(annotations)]})
    evidence={"cocoSha256":digest(coco),"source":{
        "evidenceSha256":sha,"revisionContentSha256":json_object(raw)["revisionContentSha256"],
        "policySha256":sorted(policy_shas),"instances":instances,
        "policySources":sources}}
    return {"cocoBytes":coco,"evidence":evidence,"previewSha256":digest(canonical(evidence))}
