"""Typed semantic values independent of geometry; immutable revision sidecar."""
from __future__ import annotations

import json
import math
import re

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
EMPTY = {"material": {}, "instances": {}}


def definitions(snapshot):
    return snapshot["attributeDefinitions"]


def check_definitions(snapshot):
    items = definitions(snapshot)
    if not isinstance(items,list) or len(items)>64:
        raise ValueError("Invalid attribute definition count")
    classes = {c["categoryId"]:c for c in snapshot["categories"]}
    seen = set()
    for d in items:
        required_fields={"attributeId","name","scope","categoryIds","type","required","constraints"}
        if not isinstance(d,dict) or not required_fields<=set(d) or set(d)-required_fields-{"augmentationPolicy"}:
            raise ValueError("Invalid attribute definition fields")
        policy=d.get("augmentationPolicy","REVIEW")
        if policy not in ("REVIEW","INHERIT") or (policy=="INHERIT" and d["scope"]!="INSTANCE"):
            raise ValueError("Invalid attribute augmentationPolicy: only instance invariants may be inherited")
        key = d["attributeId"]
        if not isinstance(key,str) or not ID.fullmatch(key) or key in seen:
            raise ValueError("Invalid or duplicate attribute ID")
        seen.add(key)
        if not isinstance(d["name"],str) or not d["name"].strip() or len(d["name"])>200:
            raise ValueError("Invalid attribute name")
        if d["scope"] not in ("MATERIAL","INSTANCE") or type(d["required"]) is not bool:
            raise ValueError("Invalid attribute scope/required")
        ids = d["categoryIds"]
        if not isinstance(ids,list) or not ids or any(not isinstance(c,str) or c not in classes for c in ids) or len(set(ids))!=len(ids):
            raise ValueError("Invalid attribute category references")
        if any(not classes[c]["assignable"] or classes[c]["scope"] not in (d["scope"],"BOTH") for c in ids):
            raise ValueError("Attribute scope/category mismatch")
        kind, limits = d["type"],d["constraints"]
        if not isinstance(limits,dict):
            raise ValueError("Invalid attribute constraints")
        if kind=="ENUM":
            opts = limits.get("options")
            if set(limits)!={"options"} or not isinstance(opts,list) or not 1<=len(opts)<=100 or any(not isinstance(v,str) or not ID.fullmatch(v) for v in opts) or len(set(opts))!=len(opts):
                raise ValueError("Invalid enum options")
        elif kind=="BOOL":
            if limits: raise ValueError("Boolean constraints must be empty")
        elif kind in ("INT","DECIMAL"):
            if set(limits)!={"min","max"} or any(not numeric(v,kind) for v in limits.values()) or limits["min"]>limits["max"]:
                raise ValueError("Invalid numeric range")
        elif kind=="TEXT":
            if set(limits)!={"maxLength"} or type(limits["maxLength"]) is not int or not 1<=limits["maxLength"]<=2000:
                raise ValueError("Invalid text length")
        else:
            raise ValueError("Unsupported attribute type")


def numeric(v,kind):
    return type(v) in ((int,) if kind=="INT" else (int,float)) and abs(v)<=10**12 and math.isfinite(v)


def applicable(snapshot, scope, categories):
    return [d for d in definitions(snapshot) if d["scope"]==scope and set(d["categoryIds"]) & set(categories)]


def check_values(snapshot, scope, categories, values, *, complete=False):
    allowed = {d["attributeId"]:d for d in applicable(snapshot,scope,categories)}
    if not isinstance(values,dict) or set(values)-set(allowed):
        raise ValueError("Foreign or inapplicable attribute")
    for key,d in allowed.items():
        if key not in values:
            if complete and d["required"]:
                raise ValueError("REQUIRED_ATTRIBUTE: "+key)
            continue
        v = values[key]
        kind,lim = d["type"],d["constraints"]
        valid = (kind=="ENUM" and isinstance(v,str) and v in lim["options"] or
                 kind=="BOOL" and type(v) is bool or
                 kind in ("INT","DECIMAL") and numeric(v,kind) and lim["min"]<=v<=lim["max"] or
                 kind=="TEXT" and isinstance(v,str) and bool(v.strip()) and len(v)<=lim["maxLength"])
        if not valid:
            raise ValueError("INVALID_ATTRIBUTE: "+key)
    return values


def check_payload(snapshot, labels, objects, payload, *, complete=False):
    if not isinstance(payload,dict) or set(payload)!={"material","instances"}:
        raise ValueError("Invalid semantic attribute payload")
    check_values(snapshot,"MATERIAL",labels,payload["material"],complete=complete)
    by_id = {o["id"]:o for o in objects}
    entries = payload["instances"]
    if not isinstance(entries,dict) or set(entries)-set(by_id):
        raise ValueError("Foreign attribute instance")
    for key,obj in by_id.items():
        check_values(snapshot,"INSTANCE",[obj["categoryId"]],entries.get(key,{}),complete=complete)
    return payload


OBSERVATION_STATES = ("PRESENT","ABSENT","UNKNOWN","NOT_ASSESSABLE")


def observation_definitions(snapshot, objects, instance_ids):
    """Existing administrator-defined independent observed attributes only.

    No inference from names, geometry, model output, or a presumed face class.
    This is a restricted R9 editor capability, not a new taxonomy contract.
    """
    return {obj["id"]:[d for d in applicable(snapshot,"INSTANCE",[obj["categoryId"]])
                       if d["type"]=="ENUM" and set(d["constraints"]["options"])==set(OBSERVATION_STATES)
                       and d.get("augmentationPolicy","REVIEW")=="REVIEW"]
            for obj in objects if obj["id"] in instance_ids}


def check_observation_transition(snapshot, labels, objects, before, after, instance_ids):
    """Validate complete existing payload and restrict differences to the admitted scope."""
    from .training_class_mapping import canonical, require
    check_payload(snapshot,labels,objects,before,complete=True)
    check_payload(snapshot,labels,objects,after,complete=True)
    require(canonical(before["material"])==canonical(after["material"]),"KEYPOINT_ATTRIBUTE_MATERIAL")
    allowed=observation_definitions(snapshot,objects,instance_ids)
    for identifier in before["instances"].keys()|after["instances"].keys():
        old=before["instances"].get(identifier,{})
        new=after["instances"].get(identifier,{})
        keys={d["attributeId"] for d in allowed.get(identifier,[])}
        require(canonical({k:v for k,v in old.items() if k not in keys})==
                canonical({k:v for k,v in new.items() if k not in keys}),"KEYPOINT_ATTRIBUTE_SCOPE")
        if not keys:
            require((identifier in before["instances"])==(identifier in after["instances"]),
                    "KEYPOINT_ATTRIBUTE_SCOPE")
    return after


def read(db, identifier, revision, *, required_record=False):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='revision_attributes'").fetchone()
    row = db.execute("SELECT payload FROM revision_attributes WHERE asset_id=? AND revision=?",(identifier,revision)).fetchone() if exists else None
    if row is None and required_record:
        raise ValueError("Missing immutable attribute revision")
    return json.loads(row["payload"]) if row else {"material":{},"instances":{}}


def record(db, identifier, revision, objects, supplied=None):
    from .semantic_binding import binding, snapshot_for
    bound = binding(db,identifier)
    if bound is None:
        if supplied is not None: raise ValueError("Attributes require project taxonomy")
        return
    snapshot = snapshot_for(db,bound)
    labels = json.loads(bound["material_json"])
    payload = supplied
    if payload is None:
        payload = {"material":{},"instances":{}}
        previous = db.execute("""SELECT s.sha,s.material_json,a.objects_json FROM semantic_revision_bindings s
            JOIN annotation_revisions a ON a.asset_id=s.asset_id AND a.revision=s.revision
            WHERE s.asset_id=? AND s.revision=?""",(identifier,revision-1)).fetchone()
        if previous and previous["sha"]==bound["sha"]:
            old = read(db,identifier,revision-1,required_record=bool(definitions(snapshot)))
            if previous["material_json"]==bound["material_json"]:
                payload["material"] = old["material"]
            by_id = {o["id"]:o for o in json.loads(previous["objects_json"])}
            payload["instances"] = {o["id"]:old["instances"][o["id"]] for o in objects
                if by_id.get(o["id"])==o and o["id"] in old["instances"]}
    check_payload(snapshot,labels,objects,payload)
    if definitions(snapshot):
        db.execute("""CREATE TABLE IF NOT EXISTS revision_attributes (
            asset_id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(asset_id,revision), FOREIGN KEY(asset_id,revision)
            REFERENCES annotation_revisions(asset_id,revision))""")
        db.execute("INSERT INTO revision_attributes VALUES (?,?,?)",(identifier,revision,
                   json.dumps(payload,ensure_ascii=False,sort_keys=True,allow_nan=False)))
    elif payload != EMPTY:
        raise ValueError("No attribute definitions")


def sara_inheritance(db, parent_id, parent_revision, child_id, objects):
    """Copy only explicitly declared invariant instance attributes by exact ID/category.

    Material categories remain unresolved; material and other attributes require review.
    The original revision and its pinned taxonomy remain immutable.
    """
    from .semantic_binding import binding, revision_binding, snapshot_for
    parent=binding(db,parent_id)
    child=binding(db,child_id)
    if parent is None and child is None:
        return None
    pinned=revision_binding(db,parent_id,parent_revision)
    if parent is None or child is None or pinned is None or any(
            pinned[k]!=child[k] for k in ("project_id","taxonomy_id","version","sha")):
        raise ValueError("SARA_ATTRIBUTE_TAXONOMY_MISMATCH")
    snap=snapshot_for(db,pinned)
    if not definitions(snap):
        return None
    previous=read(db,parent_id,parent_revision,required_record=True)
    row=db.execute("SELECT objects_json FROM annotation_revisions WHERE asset_id=? AND revision=?",
                   (parent_id,parent_revision)).fetchone()
    if row is None:
        raise ValueError("SARA_ATTRIBUTE_PARENT_REVISION_MISSING")
    before={o["id"]:o["categoryId"] for o in json.loads(row[0])}
    values={}
    for obj in objects:
        key,category=obj["id"],obj["categoryId"]
        if before.get(key)!=category:
            continue
        old=previous["instances"].get(key,{})
        copied={d["attributeId"]:old[d["attributeId"]]
                for d in applicable(snap,"INSTANCE",[category])
                if d.get("augmentationPolicy","REVIEW")=="INHERIT" and d["attributeId"] in old}
        if copied:
            values[key]=copied
    return check_payload(snap,json.loads(child["material_json"]),objects,{"material":{},"instances":values})
