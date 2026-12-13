"""Bounded single-material COCO import preview; no workspace or authority writes."""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import PurePosixPath
import numpy as np
from pycocotools import mask as cm
from .geometry import validate_objects, checked_rle, mask_from_array, coco_stats
from .project_taxonomy import _unique, _invalid_constant

MAX_JSON=8*1024*1024
MAX_RECORDS=10000
MAX_PIXELS=60_000_000
MAX_RASTER_WORK=120_000_000


def require(ok,message):
    if not ok:
        raise ValueError(message)


def positive_id(value):
    require(type(value) is int and 0<value<=2**53-1,"Invalid COCO ID")
    return value


def index(rows):
    require(isinstance(rows,list) and len(rows)<=MAX_RECORDS,"COCO record limit")
    result={}
    for row in rows:
        require(isinstance(row,dict),"Invalid COCO record")
        key=positive_id(row.get("id"))
        require(key not in result,"Duplicate COCO ID")
        result[key]=row
    return result


def safe_name(value):
    require(isinstance(value,str) and 0<len(value)<=512 and
            not any(ord(c)<32 for c in value) and "\\" not in value and ":" not in value,
            "Invalid COCO file name")
    require(not PurePosixPath(value).is_absolute() and
            all(p not in ("",".","..") for p in value.split("/")),"Unsafe COCO file name")
    return value


def dimensions(row):
    w,h=row.get("width"),row.get("height")
    require(type(w) is int and type(h) is int and 0<w and 0<h and w*h<=MAX_PIXELS,
            "Invalid image dimensions")
    return w,h


def numbers(values,n):
    require(isinstance(values,list) and len(values)==n and
            all(type(x) in (int,float) and abs(x)<=MAX_PIXELS and math.isfinite(x)
                for x in values),"Invalid geometry numbers")
    return values


def polygon(flat,w,h,identifier,category):
    require(isinstance(flat,list) and 6<=len(flat)<=10000 and len(flat)%2==0,
            "Invalid polygon coordinates")
    numbers(flat,len(flat))
    return validate_objects([{"id":identifier,"categoryId":category,
                              "points":[flat[i:i+2] for i in range(0,len(flat),2)]}],
                            w,h,{category})[0]


def segmentation(value,w,h,identifier,category):
    if isinstance(value,list):
        require(0<len(value)<=64,"Invalid polygon components")
        require(all(isinstance(p,list) for p in value) and
                sum(len(p) for p in value)<=10000,"Polygon vertex budget")
        parts=[polygon(p,w,h,identifier,category) for p in value]
        if len(parts)==1:
            return parts[0]
        # COCO polygon components are unioned, never interpreted as holes.
        encoded=cm.frPyObjects(value,h,w)
        raster=cm.decode(cm.merge(encoded))
    else:
        require(isinstance(value,dict) and set(value)=={"size","counts"} and
                value["size"]==[h,w] and
                all(type(x) is int for x in value["size"]),"Invalid RLE fields")
        counts=value["counts"]
        if isinstance(counts,str):
            encoded=checked_rle(value,w,h)
            raster=cm.decode({"size":encoded["size"],"counts":counts.encode("ascii")})
        else:
            require(isinstance(counts,list) and 0<len(counts)<=w*h+1 and
                    all(type(x) is int and 0<=x<=w*h and (i==0 or x>0)
                        for i,x in enumerate(counts)) and sum(counts)==w*h,
                    "Invalid uncompressed RLE")
            raster=cm.decode(cm.frPyObjects(value,h,w))
    return {"id":identifier,"categoryId":category,"geometryType":"MASK",
            "maskRle":mask_from_array(raster,w,h)}


def preview(raw,*,image_id,canonical_size,canonical_sha256,category_map,allowed_categories):
    """Caller must identify an existing canonical asset and explicitly map categories.
    This preview binds the supplied digest but does not verify image bytes or persist it.
    Only selected-image geometry is decoded. No external filenames are opened.
    """
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_JSON,"COCO JSON size limit")
    doc=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_invalid_constant)
    require(isinstance(doc,dict),"Expected COCO document")
    images=index(doc.get("images"))
    categories=index(doc.get("categories"))
    anns=index(doc.get("annotations"))
    for row in images.values():
        dimensions(row)
        safe_name(row.get("file_name"))
    for row in categories.values():
        require(isinstance(row.get("name"),str) and 0<len(row["name"].strip())<=200,
                "Invalid category name")
    for row in anns.values():
        require(positive_id(row.get("image_id")) in images and
                positive_id(row.get("category_id")) in categories,"Dangling COCO reference")
    selected=images.get(positive_id(image_id))
    require(selected is not None,"Unknown selected image")
    w,h=dimensions(selected)
    require(tuple(canonical_size)==(w,h),"Canonical dimensions mismatch")
    require(isinstance(canonical_sha256,str) and len(canonical_sha256)==64 and
            all(c in "0123456789abcdef" for c in canonical_sha256),"Invalid canonical digest")
    require(isinstance(category_map,dict) and all(type(k) is int and k in categories and
                isinstance(v,str) and v in allowed_categories for k,v in category_map.items()),
            "Invalid explicit category mapping")
    selected_anns=[row for row in anns.values() if row["image_id"]==image_id]
    require(len(selected_anns)<=200 and len(selected_anns)*w*h<=MAX_RASTER_WORK,
            "Selected image annotation/raster budget")
    objects=[]
    warnings=[]
    mapping=[]
    detection=[]
    for row in selected_anns:
        external=row["category_id"]
        require(external in category_map,"Missing explicit category mapping")
        category=category_map[external]
        identifier="coco-"+str(row["id"])
        require(type(row.get("iscrowd",0)) is int and row.get("iscrowd",0)==0,
                "Crowd semantics unsupported; no silent conversion")
        require(not any(k in row for k in ("keypoints","num_keypoints","attributes")),
                "Unsupported annotation semantics")
        box=numbers(row.get("bbox"),4)
        x,y,bw,bh=box
        require(x>=0 and y>=0 and bw>0 and bh>0 and x+bw<=w+1e-6 and y+bh<=h+1e-6,
                "Invalid bounding box")
        seg=row.get("segmentation")
        if seg is None or seg==[]:
            # Bounding boxes are detection geometry, NOT ground-truth segmentation.
            # Keep separately; a later explicit detection import policy is required.
            detection.append({"externalId":row["id"],"categoryId":category,"bbox":box})
            continue
        obj=segmentation(seg,w,h,identifier,category)
        stats=coco_stats(obj,w,h)
        # Standard COCO polygon area may be continuous rather than raster area.
        # Surface discrepancies; never rewrite silently or infer approval.
        if "area" in row:
            area=numbers([row["area"]],1)[0]
            require(area>0,"Invalid declared area")
            if abs(area-stats["area"])>1e-6:
                warnings.append({"externalId":row["id"],"code":"AREA_RECOMPUTED",
                                 "external":area,"canonical":stats["area"]})
        if any(abs(a-b)>1e-6 for a,b in zip(box,stats["bbox"])):
            warnings.append({"externalId":row["id"],"code":"BBOX_RECOMPUTED",
                             "external":box,"canonical":stats["bbox"]})
        objects.append(obj)
        mapping.append({"externalId":row["id"],"localCandidateId":identifier,
                        "externalCategoryId":external,"categoryId":category})
    objects=validate_objects(objects,w,h,allowed_categories)
    return {"scope":"PREVIEW_ONLY_NOT_DRAFT_OR_AUTHORITY_ADMISSION",
            "documentSha256":hashlib.sha256(raw).hexdigest(),
            "canonicalSha256":canonical_sha256,"imageId":image_id,"fileName":selected["file_name"],
            "size":[w,h],"objects":objects,"mapping":mapping,"detectionOnly":detection,
            "warnings":warnings,"disposition":"UNLABELED" if not selected_anns else "REVIEW_REQUIRED",
            "canCommit":False}
