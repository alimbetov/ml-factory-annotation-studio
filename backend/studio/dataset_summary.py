"""Statistical passport of a frozen dataset; counts are not training admission."""
from collections import Counter
import re
import secrets
import time
import uuid

from .mock_submission import require
from .mock_dataset import SPLITS

def new_package_id():
    # RFC 9562 UUIDv7: 48-bit Unix milliseconds, version 7, RFC variant,
    # 74 random bits. Python 3.12 has no uuid.uuid7().
    value=((time.time_ns()//1_000_000)<<80)|(7<<76)|(secrets.randbits(12)<<64)|(2<<62)|secrets.randbits(62)
    return str(uuid.UUID(int=value))

def filenames(project,package_id):
    require(isinstance(project,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",project),"Unsafe project code")
    require(isinstance(package_id,str),"Invalid package ID")
    parsed=uuid.UUID(package_id)
    require(str(parsed)==package_id and parsed.version==7 and parsed.variant==uuid.RFC_4122,"Invalid UUIDv7")
    prefix=project.upper()+"_"+package_id
    return {"archive":prefix+"_dataset.zip","summary":prefix+"_dataset-summary.json"}

def summarize(package_id,frozen,taxonomy,taxonomy_version,coco,image_files,metadata):
    """Counts per actual COCO image/instance, not ZIP members or filename suffixes."""
    names=filenames(frozen["projectId"],package_id)
    cats=[c for c in taxonomy["categories"] if c["active"] and c["assignable"]]
    instance={c["cocoId"]:c for c in cats if c["scope"] in ("INSTANCE","BOTH")}
    material={c["categoryId"]:c for c in cats if c["scope"] in ("MATERIAL","BOTH")}
    by_code={c["code"]:c for c in material.values()}
    items={i["imageId"]:i for i in frozen["items"]}
    require(len(items)==len(frozen["items"])==len(coco["images"])==len(image_files),"Summary image inventory mismatch")
    require({c["id"]:c["name"] for c in coco["categories"]}=={k:v["name"] for k,v in instance.items()},"Summary taxonomy mismatch")
    require(len({c["code"] for c in cats})==len(cats),"Duplicate taxonomy code")
    images={};paths=set();records={};groups={};sources={}
    for im in coco["images"]:
        require(type(im["id"]) is int and im["id"] not in images and im["file_name"] not in paths,"Duplicate COCO image")
        f=image_files[im["file_name"]];item=items[f["imageId"]];meta=metadata[f["imageId"]]
        require(f["imageId"] not in records and f["split"]==item["split"] in SPLITS and (im["width"],im["height"])==(f["width"],f["height"]),"Summary image mismatch")
        require(f["kind"] in ("CANONICAL_IMAGE","AUGMENTED_IMAGE"),"Summary image kind")
        require(f["kind"]!="AUGMENTED_IMAGE" or f["split"]=="TRAIN","SARA_TRAIN_ONLY")
        require(groups.setdefault(item["groupId"],f["split"])==f["split"] and sources.setdefault(item["sourceSha256"],f["split"])==f["split"],"Summary split leakage")
        record=dict(id=im["id"],item=item,derived=f["kind"]=="AUGMENTED_IMAGE",width=im["width"],height=im["height"],split=f["split"],instances=Counter(),labels=set(),negative=meta.get("imageDisposition")=="NEGATIVE")
        if "materialCategoryCodes" in meta:
            labels=meta["materialCategoryCodes"]
            require(all(code in by_code for code in labels),"Unknown material code")
            record["labels"]=set(labels)
        else:
            labels=meta.get("materialCategoryIds",[])
            require(all(key in material for key in labels),"Unknown material ID")
            record["labels"]={material[key]["code"] for key in labels}
        images[im["id"]]=record;records[f["imageId"]]=record;paths.add(im["file_name"])
    seen=set()
    for ann in coco["annotations"]:
        require(type(ann["id"]) is int and ann["id"] not in seen and ann["image_id"] in images and ann["category_id"] in instance,"Summary COCO reference mismatch")
        seen.add(ann["id"])
        images[ann["image_id"]]["instances"][ann["category_id"]]+=1
    rows=list(images.values())
    # imageDisposition lives on annotation.json; caller supplies it from that exact document.
    for row in rows:require(not row["negative"] or not row["instances"],"Negative image has instances")
    def counts(rr):
        return dict(originalSourceCount=len({(r["item"]["sourceId"],r["item"]["sourceVersion"]) for r in rr}),
            independentGroupCount=len({r["item"]["groupId"] for r in rr}),
            canonicalImageCount=sum(not r["derived"] for r in rr),
            augmentedImageCount=sum(r["derived"] for r in rr),totalImageCount=len(rr),
            totalInstanceCount=sum(sum(r["instances"].values()) for r in rr),
            negativeImageCount=sum(r["negative"] for r in rr))
    def class_counts(rr,c,scope):
        if scope=="INSTANCE":
            selected=[r for r in rr if r["instances"][c["cocoId"]]]
            n=lambda r:r["instances"][c["cocoId"]]
        else:
            selected=[r for r in rr if c["code"] in r["labels"]]
            n=lambda r:0
        return dict(independentGroupCount=len({r["item"]["groupId"] for r in selected}),
            canonicalIndependentGroupCount=len({r["item"]["groupId"] for r in selected if not r["derived"]}),
            canonicalImageCount=sum(not r["derived"] for r in selected),augmentedImageCount=sum(r["derived"] for r in selected),
            canonicalInstanceCount=sum(n(r) for r in selected if not r["derived"]),
            augmentedInstanceCount=sum(n(r) for r in selected if r["derived"]),totalInstanceCount=sum(n(r) for r in selected))
    def distribution(categories,scope):
        return [dict(category_code=c["code"],category_title=c["name"],**class_counts(rows,c,scope),
                     splits={s:class_counts([r for r in rows if r["split"]==s],c,scope) for s in sorted(SPLITS)})
                for c in sorted(categories,key=lambda c:c["code"])]
    return dict(schemaVersion="1.0.0",packageId=package_id,projectId=frozen["projectId"],
        projectCode=frozen["projectId"].upper(),datasetId=frozen["datasetId"],datasetVersion=frozen["version"],
        createdAt=frozen["createdAt"],taxonomyVersion=taxonomy_version,taxonomySha256=frozen["taxonomySha256"],
        mode="MOCK",qualification="PREPARATION_ONLY",trainingEligible=False,files=names,
        summary=counts(rows),dimensions=[dict(width=w,height=h,**counts([r for r in rows if (r["width"],r["height"])==(w,h)]))
            for w,h in sorted({(r["width"],r["height"]) for r in rows})],
        classDistribution=distribution(instance.values(),"INSTANCE"),
        materialClassDistribution=distribution(material.values(),"MATERIAL"),
        splits={s:counts([r for r in rows if r["split"]==s]) for s in sorted(SPLITS)})
