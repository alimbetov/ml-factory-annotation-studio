"""Strict, isolated Keypoints COCO import preview.

Import only changes points on already-bound instances. Geometry, taxonomy and
authority are never inferred from an external document.
"""
from .coco_import_preview import MAX_JSON, catalog, dimensions, index, numbers, positive_id, safe_name
from .cv2d_keypoint_policy import _verify_keypoint_evidence_set, build_keypoint_evidence_set
from .cv2d_keypoint_coco_candidate import project_keypoints_candidate
from .cv2d_keypoints import normalize_definition
from .training_class_mapping import canonical, digest, json_object, require


def preview_keypoints_import(raw, reference_png, canonical_png, image_id, category_map,
                             instance_map, source_definitions, policy_sha, evidence,
                             evidence_sha, descriptor, taxonomy, revision, pins, *,
                             geometry_intent=None, iste_ancestor=None):
    """Prepare a complete point-only draft change without writing anything.

    category_map maps COCO category IDs to taxonomy IDs; instance_map maps
    COCO annotation IDs to existing instance IDs. Source definitions must be
    explicitly supplied and exactly match the target pinned definitions.
    """
    require(type(raw) is bytes and 0<len(raw)<=MAX_JSON, "KEYPOINT_IMPORT_SIZE")
    require(type(canonical_png) is bytes and type(reference_png) is bytes
            and reference_png==canonical_png and digest(canonical_png)==revision["imageSha256"],
            "KEYPOINT_IMPORT_IMAGE_IDENTITY")
    positive_id(image_id)
    _, context = _verify_keypoint_evidence_set(evidence,evidence_sha,descriptor,taxonomy,
        revision,pins,geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
    require(policy_sha in pins, "KEYPOINT_IMPORT_POLICY")
    policy=json_object(pins[policy_sha])
    require(policy.get("taskProfile")=="KEYPOINT_DETECTION", "KEYPOINT_IMPORT_POLICY")
    images,categories,annotations=catalog(raw)
    require(image_id in images and dimensions(images[image_id])==
            (revision["width"],revision["height"]), "KEYPOINT_IMPORT_IMAGE")
    safe_name(images[image_id]["file_name"])
    selected={i:a for i,a in annotations.items() if a["image_id"]==image_id}
    definitions=policy["landmarkDefinitions"]
    require(type(category_map) is dict and bool(category_map) and
            all(type(k) is int and k in categories and isinstance(v,str)
                for k,v in category_map.items()) and len(set(category_map.values()))==len(category_map),
            "KEYPOINT_IMPORT_CATEGORY_MAP")
    require(type(source_definitions) is dict and set(source_definitions)==set(category_map),
            "KEYPOINT_IMPORT_SOURCE_DEFINITIONS")
    from .cv2d_task_policy import _revision
    _, taxonomy_categories, objects, _, _ = _revision(descriptor,taxonomy,revision)
    target={k:c for k,c in taxonomy_categories.items() if c["code"] in definitions}
    require(set(category_map.values())==set(target), "KEYPOINT_IMPORT_CATEGORY_SCOPE")
    for external,key in category_map.items():
        schema=definitions[target[key]["code"]]
        require(normalize_definition(source_definitions[external])==schema,
                "KEYPOINT_IMPORT_SCHEMA_MISMATCH")
        cat=categories[external]
        require(cat.get("name")==target[key]["name"] and
                cat.get("keypoints")==[s["name"] for s in schema["slots"]] and
                canonical(cat.get("skeleton"))==canonical([
                    [1+next(i for i,s in enumerate(schema["slots"]) if s["id"]==a),
                     1+next(i for i,s in enumerate(schema["slots"]) if s["id"]==b)]
                    for a,b in schema["edges"]]), "KEYPOINT_IMPORT_CATEGORY_SCHEMA")
    scoped={o["id"]:o for o in objects if o["categoryId"] in target}
    require(type(instance_map) is dict and set(instance_map)==set(selected)
            and all(type(k) is int and k>0 and isinstance(v,str) for k,v in instance_map.items())
            and len(set(instance_map.values()))==len(instance_map)
            and set(instance_map.values())==set(scoped) and bool(scoped),
            "KEYPOINT_IMPORT_INSTANCE_MAP")
    content=json_object(evidence)["landmarkContent"]
    rows={row["instanceId"]:row for row in content["instances"]}
    for ext,local in instance_map.items():
        ann=selected[ext]
        require(set(ann)=={"id","image_id","category_id","keypoints","num_keypoints",
                           "bbox","area","segmentation","iscrowd"}, "KEYPOINT_IMPORT_FIELDS")
        require(type(ann["category_id"]) is int and ann["category_id"] in category_map
                and category_map[ann["category_id"]]==scoped[local]["categoryId"]
                and type(ann["iscrowd"]) is int and ann["iscrowd"]==0,
                "KEYPOINT_IMPORT_ANNOTATION")
        row=rows[local]
        values=numbers(ann["keypoints"],3*len(row["points"]))
        count=0
        for i,point in enumerate(row["points"]):
            x,y,v=values[3*i:3*i+3]
            require(type(v) is int and v in (0,1,2), "KEYPOINT_IMPORT_VISIBILITY")
            if v==0:
                require(x==0 and y==0, "KEYPOINT_IMPORT_UNLOCATED")
                point.update(state="NOT_LABELED",xy=None)
            else:
                count+=1
                point.update(state="VISIBLE" if v==2 else "OCCLUDED_LABELED",xy=[x,y])
        require(type(ann["num_keypoints"]) is int and ann["num_keypoints"]==count,
                "KEYPOINT_IMPORT_COUNT")
    claims=[(value,sha,json_object(evidence)["entries"][sha]["evidence"]["facts"])
            for sha,value in pins.items()]
    candidate,results=build_keypoint_evidence_set(descriptor,taxonomy,revision,claims,content,
        geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
    require(results[policy_sha]["status"]=="CANDIDATE_READY", "KEYPOINT_IMPORT_SUPERVISION")
    projection=project_keypoints_candidate(candidate,digest(candidate),descriptor,taxonomy,
        revision,pins,policy_sha,image_id=image_id,file_name=images[image_id]["file_name"],
        category_ids={v:k for k,v in category_map.items()},
        annotation_ids={v:k for k,v in instance_map.items()},
        geometry_intent=geometry_intent,iste_ancestor=iste_ancestor)
    for expected in projection["coco"]["annotations"]:
        actual=selected[expected["id"]]
        numbers(actual["bbox"],4)
        numbers([actual["area"]],1)
        require(actual["bbox"]==expected["bbox"] and actual["area"]==expected["area"]
                and canonical(actual["segmentation"])==canonical(expected["segmentation"]),
                "KEYPOINT_IMPORT_GEOMETRY_CHANGED")
    identity={"documentSha256":digest(raw),"imageSha256":revision["imageSha256"],
              "imageId":revision["imageId"],"revision":revision["annotationRevision"],
              "evidenceSha256":evidence_sha,"policySha256":policy_sha,
              "categoryMap":sorted(category_map.items()),"instanceMap":sorted(instance_map.items()),
              "sourceDefinitions":sorted((k,digest(canonical(v))) for k,v in source_definitions.items()),
              "candidateSha256":digest(candidate)}
    return {"content":json_object(candidate)["landmarkContent"],
            "previewSha256":digest(canonical(identity)), "identity":identity,
            "scope":"DRAFT_POINTS_ONLY", "unlocatedImport":"NOT_LABELED"}


def _read_bound(root,session,identifier,expected,evidence_sha,operation):
    from .cv2d_keypoint_storage import _directory, _verify_fenced_scopes, _selected_pair, _verified_revision
    from .cv2d_revision_draft import _context
    from .db import transaction
    root=_directory(root)
    _verify_fenced_scopes(root)
    with _selected_pair(root,session) as (studio,authority,descriptor,taxonomy):
        with transaction(studio.db_path) as db:
            asset,revision,provenance=_context(studio,db,session,authority,identifier,expected,descriptor,taxonomy)
            current,pins,intent=_verified_revision(db,session,authority,identifier,revision,provenance,
                descriptor,taxonomy,evidence_sha)
            return operation(asset,revision,descriptor,taxonomy,current,pins,intent)


def read_keypoint_coco_preview(root,session,identifier,expected,evidence_sha,policy_sha=None,*,all_policies=False):
    """Read the saved revision only; the UI cannot promote a draft."""
    from .cv2d_task_policy import _revision
    from .cv2d_keypoint_coco_candidate import preview_keypoints_coco_candidate,preview_keypoints_coco_union
    require(type(all_policies) is bool and not (all_policies and policy_sha is not None),"KEYPOINT_COCO_POLICY")
    def operation(asset,revision,descriptor,taxonomy,current,pins,intent):
        options=sorted(sha for sha,raw in pins.items()
                       if json_object(raw)["taskProfile"]=="KEYPOINT_DETECTION")
        if all_policies:
            preview=preview_keypoints_coco_union(current["evidence"],evidence_sha,descriptor,taxonomy,
                revision,pins,policy_shas=options,image_id=1,file_name="image.png",
                geometry_intent=intent,iste_ancestor=current.get("isteAncestor"))
            return dict(preview,image=asset["canonical_blob"],revision=expected,policies=options)
        if policy_sha is None:
            return {"policies":options}
        require(policy_sha in options,"KEYPOINT_IMPORT_POLICY")
        _,cats,objects,_,_=_revision(descriptor,taxonomy,revision)
        codes=json_object(pins[policy_sha])["landmarkDefinitions"]
        category_ids={k:i+1 for i,k in enumerate(sorted(k for k,c in cats.items() if c["code"] in codes))}
        annotation_ids={k:i+1 for i,k in enumerate(sorted(o["id"] for o in objects
                                                         if o["categoryId"] in category_ids))}
        preview=preview_keypoints_coco_candidate(current["evidence"],evidence_sha,descriptor,taxonomy,
            revision,pins,policy_sha,image_id=1,file_name="image.png",category_ids=category_ids,
            annotation_ids=annotation_ids,geometry_intent=intent,iste_ancestor=current.get("isteAncestor"))
        return dict(preview,image=asset["canonical_blob"],revision=expected,policies=options)
    return _read_bound(root,session,identifier,expected,evidence_sha,operation)


def read_keypoint_import_preview(root,session,identifier,expected,evidence_sha,request):
    def operation(asset,revision,descriptor,taxonomy,current,pins,intent):
        return preview_keypoints_import(**request,canonical_png=asset["canonical_blob"],
            evidence=current["evidence"],evidence_sha=evidence_sha,descriptor=descriptor,
            taxonomy=taxonomy,revision=revision,pins=pins,geometry_intent=intent,
            iste_ancestor=current.get("isteAncestor"))
    return _read_bound(root,session,identifier,expected,evidence_sha,operation)


def apply_keypoint_import(root,session,identifier,expected,evidence_sha,request,preview_sha,*,confirmed,
                          checkpoint=lambda phase:None):
    """Rebuild under the existing revision lock and append one draft atomically."""
    from .cv2d_keypoint_storage import _append_keypoint_revision
    require(confirmed is True,"KEYPOINT_IMPORT_CONFIRMATION")
    return _append_keypoint_revision(root,session,identifier,expected,evidence_sha,
        import_request=request,preview_sha=preview_sha,confirmed=confirmed,checkpoint=checkpoint)
