"""Independent bounded COCO reader for real Studio per-image submission ZIPs.
No Studio geometry or export imports. Not authorization or semantic expert review.
"""
import hashlib
import io
import json
import math
import zipfile
from PIL import Image
from pycocotools.coco import COCO
from pycocotools import mask as cm
import numpy as np

NAMES={"annotation.json","instances.coco.json","metadata.json","taxonomy.json",
       "qc-report.json","images/canonical.png","manifest.json","checksums.sha256"}


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def strict(raw):
    def unique(pairs):
        value={}
        for k,v in pairs:
            require(k not in value,"Duplicate JSON key")
            value[k]=v
        return value
    def invalid(v):
        raise ValueError("Non-finite JSON constant")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=invalid)


def bounded_rle(counts,w,h):
    # Validate compressed runs before passing bytes into the native COCO decoder.
    require(isinstance(counts,str) and 0<len(counts)<=min(8*1024*1024,2*w*h+16),"RLE length")
    pos=total=number=0
    prev=[0,0]
    while pos<len(counts):
        value=shift=0
        while True:
            require(pos<len(counts) and shift<=35,"RLE encoding")
            code=ord(counts[pos])-48
            pos+=1
            require(0<=code<=63,"RLE encoding")
            value|=(code&31)<<shift
            shift+=5
            if not code&32:
                if code&16:
                    value-=1<<shift
                break
        if number>2:
            value+=prev[number%2]
        require(value>=0 and (value>0 or number==0) and total+value<=w*h,"RLE runs")
        prev[number%2]=value
        total+=value
        number+=1
    require(total==w*h,"RLE pixel count")
    return {"size":[h,w],"counts":counts.encode("ascii")}


def polygon_rle(poly,w,h):
    require(isinstance(poly,list) and 1<=len(poly)<=200 and all(
        isinstance(p,list) and 6<=len(p)<=10000 and len(p)%2==0 and all(
            type(v) in (float,int) and math.isfinite(v) and 0<=v<=(w if j%2==0 else h)
            for j,v in enumerate(p)) for p in poly),"Polygon bounds")
    return cm.merge(cm.frPyObjects(poly,h,w))


def inspect_submission(raw):
    require(isinstance(raw,bytes) and len(raw)<=128*1024*1024,"ZIP size limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        require(len(infos)==len(NAMES) and {i.filename for i in infos}==NAMES,"ZIP inventory")
        require(all(i.compress_type==zipfile.ZIP_STORED and not i.is_dir() and not (i.flag_bits&1) for i in infos)
                and sum(i.file_size for i in infos)<=128*1024*1024,"ZIP format/size")
        files={i.filename:z.read(i) for i in infos}
    expected="".join(digest(files[k])+"  "+k+"\n" for k in sorted(NAMES-{"checksums.sha256"})).encode()
    require(files["checksums.sha256"]==expected,"Checksum inventory")
    m,a,c,t,q=(strict(files[k]) for k in ("manifest.json","annotation.json","instances.coco.json","taxonomy.json","qc-report.json"))
    inventory=m["files"]
    require(len(inventory)==6 and {f["path"] for f in inventory}==NAMES-{"manifest.json","checksums.sha256"},"Manifest inventory")
    for f in inventory:
        require(f["sha256"]==digest(files[f["path"]]) and f["sizeBytes"]==len(files[f["path"]]),"Manifest integrity")
    im=a["image"]
    require(im["sha256"]==digest(files["images/canonical.png"]) and m["imageRefs"]==[dict(im,location="EMBEDDED",path="images/canonical.png")],"Image identity")
    w,h=im["width"],im["height"]
    require(type(w) is int and type(h) is int and 0<w*h<=60_000_000 and w>0 and h>0,"Image size")
    with Image.open(io.BytesIO(files["images/canonical.png"])) as p:
        require(p.format=="PNG" and p.size==(w,h) and p.n_frames==1,"PNG mismatch")
        p.load()
    require(a["projectId"]==m["projectId"]==t["projectId"] and a["taxonomyVersion"]==m["taxonomyVersion"]==t["taxonomyVersion"],"Taxonomy context")
    require(q["assetId"]==im["imageId"] and q["revision"]==a["revision"] and q["preflightPassed"] is True,"QC identity")
    from scripts.category_wire_independent import validate_category_profile
    validate_category_profile(a,strict(files["metadata.json"]),t)
    cats={v["categoryId"]:v for v in t["categories"] if v["active"] and v["assignable"] and v["scope"] in ("INSTANCE","BOTH")}
    actual=c["categories"]
    require(len(actual)==len(cats) and all(type(v["id"]) is int for v in actual) and
            {v["id"]:v["name"] for v in actual}=={v["cocoId"]:v["name"] for v in cats.values()},"Category mapping")
    require(len(c["images"])==1,"COCO image inventory")
    row=c["images"][0]; image_id=row["id"]
    require(type(image_id) is int and row["file_name"]=="images/canonical.png" and (row["width"],row["height"])==(w,h),"COCO image")
    instances=a["instances"]; annotations=c["annotations"]
    require(len(instances)==len(annotations)<=200 and len({v["instanceId"] for v in instances})==len(instances),"Instance inventory")
    disposition=a["imageDisposition"]
    require((disposition=="ANNOTATED" and bool(instances)) or (disposition=="NEGATIVE" and not instances
            and t["materialRules"].get("negativeAllowed") is True),"Disposition mismatch")
    require(all(type(v["id"]) is int and type(v["image_id"]) is int and type(v["category_id"]) is int and
                v["image_id"]==image_id and type(v["iscrowd"]) is int and v["iscrowd"]==0 for v in annotations)
            and len({v["id"] for v in annotations})==len(annotations),"COCO annotation identity")
    api=COCO(); api.dataset=c; api.createIndex()
    # Studio wire profile projects instances in list order. Compare actual decoded
    # pixels to a separately decoded annotation geometry, not Studio coco_for.
    from scripts.category_wire_independent import instance_category
    for instance,ann in zip(instances,annotations):
        require(ann["category_id"]==instance_category(a,instance,t) and
                type(instance["iscrowd"]) is int and instance["iscrowd"]==0,"Instance class")
        g=instance["geometry"]
        if g["type"]=="POLYGON":
            poly=[[v for point in comp for v in point] for comp in g["components"]]
            rle=polygon_rle(poly,w,h)
        elif g["type"]=="MASK_RLE":
            require(g["encoding"]=="COCO_COMPRESSED_RLE" and g["size"]==[h,w],"RLE shape")
            rle=bounded_rle(g["counts"],w,h)
        else:
            raise ValueError("Unsupported geometry")
        expected_mask=cm.decode(rle)
        seg=ann["segmentation"]
        if isinstance(seg,dict):
            require(seg.get("size")==[h,w],"COCO RLE shape")
            bounded_rle(seg.get("counts"),w,h)
        else:
            polygon_rle(seg,w,h)
        got=api.annToMask(ann)
        require(got.shape==(h,w) and np.array_equal(expected_mask,got) and got.any(),"Mask mismatch")
        yy,xx=np.where(got)
        box=[int(xx.min()),int(yy.min()),int(xx.max()-xx.min()+1),int(yy.max()-yy.min()+1)]
        require(type(ann["area"]) in (int,float) and int(got.sum())==ann["area"] and
                len(ann["bbox"])==4 and all(type(v) in (int,float) for v in ann["bbox"]) and ann["bbox"]==box,"Area/bbox mismatch")
    return {"status":"PASS","images":1,"instances":len(instances),"disposition":disposition,"packageSha256":digest(raw)}
