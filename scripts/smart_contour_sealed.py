"""Strict research manifest preflight. Hashes attest bytes, not actual independence."""
import io,json,re
from pathlib import Path
import numpy as np
from PIL import Image
from backend.studio.images import import_image
from backend.studio.segmentation import ImageIdentity
from scripts.qualify_ai_reference import checked_path,sha,require
from scripts.hybrid_vision_r0 import prompt_coordinates

KINDS=("CRACK","SPOT","SILHOUETTE","NEGATIVE")

def sealed_manifest(root, expected):
    require(isinstance(expected,str) and re.fullmatch(r"[0-9a-f]{64}",expected),"Externally frozen manifest SHA-256 required")
    path=root/"manifest.json"
    require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=1024*1024,"Manifest path/size")
    raw=path.read_bytes()
    require(sha(raw)==expected,"Manifest checksum mismatch")
    def unique(pairs):
        result={}
        for key,value in pairs:
            require(key not in result,"Duplicate JSON key")
            result[key]=value
        return result
    data=json.loads(raw,object_pairs_hook=unique)
    require(data["version"]=="SC_SEALED_REAL_1","Manifest version")
    rows=data["images"]
    require(isinstance(rows,list) and 1<=len(rows)<=1000,"Case count")
    for r in rows:
        require(r["kind"] in KINDS and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",r["id"]),"Case identity")
        for key in ("sourceGroup","source","rights","referenceAuthor","referenceReviewer"):
            require(isinstance(r[key],str) and r[key].strip(),"Missing "+key)
        require(r["referenceAuthor"].strip().casefold()!=r["referenceReviewer"].strip().casefold(),"Distinct author/reviewer required")
        for key in ("imageSha256","canonicalSha256","maskSha256"):
            require(re.fullmatch(r"[0-9a-f]{64}",r[key]),"Invalid checksum")
    for key in ("id","image","mask","imageSha256","canonicalSha256","sourceGroup"):
        require(len({r[key].strip().casefold() for r in rows})==len(rows),"Repeated "+key)
    require(set(r["kind"] for r in rows)==set(KINDS),"All four cohorts required")
    return rows

def sealed_cases(root, expected):
    for r in sealed_manifest(root,expected):
        _,raw=checked_path(root/"images",r,"image","imageSha256")
        _,mask=checked_path(root/"masks",r,"mask","maskSha256")
        png=import_image(raw)["canonical"]
        require(sha(png)==r["canonicalSha256"],"Canonical mismatch")
        with Image.open(io.BytesIO(png)) as im:
            rgb=np.array(im.convert("RGB"))
        h,w=rgb.shape[:2]
        require(min(h,w)>=16 and h*w<=2_000_000,"Research input bounds")
        with Image.open(io.BytesIO(mask)) as im:
            require(im.format=="PNG" and im.mode in ("L","1") and im.size==(w,h) and im.n_frames==1,"Mask format/dimensions")
            values=np.array(im.convert("L"))
        require(np.isin(values,[0,255]).all(),"Nonbinary mask")
        gt=(values==255).astype(np.uint8)
        require(not gt.all() and bool(gt.any())==(r["kind"]!="NEGATIVE"),"Mask disposition")
        points=prompt_coordinates(gt)[0] if gt.any() else ()
        yield r["id"],r["kind"],rgb,gt,ImageIdentity(r["id"],sha(png),0,w,h),png,points
