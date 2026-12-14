"""Freeze 18 COCO val2017 instance targets before any model inference.
Both original archives pinned by size and SHA-256; only selected members read.
Published masks, not independent human golden or evidence of novel training data.
"""
import argparse
import hashlib
import json
import zipfile
import re
import stat
from pathlib import Path
from collections import Counter
import io
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from backend.studio.images import import_image
from scripts.prepare_psnc_reference import prompts
from scripts.qualify_ai_reference import require,sha

ARCHIVE_SHA="113a836d90195ee1f884e704da6304dfaaecff1f023f49b6ca93c4aaae470268"
IMAGE_ARCHIVE_SHA="4f7e2ccb2866ec5041993c9cf2a952bbed69647b115d0f74da7ce8f4bef82f05"
ANNOTATION_ARCHIVE_BYTES=252907541
IMAGE_ARCHIVE_BYTES=815585330
MIRROR_REVISION="5200d2cffae8121713bec767b4693bdafc0eeb0b"
CATEGORIES=("bicycle","dog","bottle","chair","potted plant","car")
BANDS={"SMALL":(.005,.03),"MEDIUM":(.03,.15),"LARGE":(.15,.65)}
LICENSES={4,5,7,8}
SEED="MLF_COCO_PUBLIC_1"
VERSION="PUBLIC_COCO_PHOTO_REFERENCE_2"
ABSOLUTE="ABSOLUTE_AREA_V1"
RELATIVE="CATEGORY_IMAGE_TERTILE_V2"

def rank(a):
    return hashlib.sha256(f"{SEED}:{a['image_id']}:{a['id']}".encode()).digest()

def eligible(a,images,cats):
    im=images[a["image_id"]]
    return (cats[a["category_id"]] in CATEGORIES and im["license"] in LICENSES
            and a["iscrowd"]==0 and isinstance(a.get("segmentation"),list)
            and bool(a["segmentation"]) and 0<im["width"]<=1600 and 0<im["height"]<=1600
            and a["area"]>=64)

def fraction(a,images):
    im=images[a["image_id"]]
    return a.get("_rasterArea",a["area"])/(im["width"]*im["height"])

def absolute_band(frac):
    return next((b for b,(lo,hi) in BANDS.items() if lo<=frac<hi),None)

def counts(candidates):
    return {c+"/"+b:{"annotations":len(rows),"distinctImages":len({a["image_id"] for a in rows})}
            for (c,b),rows in sorted(candidates.items())}

def match_slots(candidates):
    """Deterministic maximum bipartite matching, one image per category/size slot."""
    edges={}
    for slot,rows in candidates.items():
        by_image={}
        for a in sorted(rows,key=lambda a:(rank(a),a["id"])):
            by_image.setdefault(a["image_id"],a)
        edges[slot]=list(by_image.values())
    owner={};assigned={}
    def visit(slot,seen):
        for a in edges[slot]:
            im=a["image_id"]
            if im in seen:continue
            seen.add(im)
            if im not in owner or visit(owner[im],seen):
                owner[im]=slot;assigned[slot]=a
                return True
        return False
    for slot in sorted(edges,key=lambda k:(len(edges[k]),k)):
        visit(slot,set())
    return assigned

def select(data,diagnostic=None,*,allow_relative=False):
    diagnostic={} if diagnostic is None else diagnostic
    images={x["id"]:x for x in data["images"]}
    cats={x["id"]:x["name"] for x in data["categories"]}
    licenses={x["id"]:x for x in data["licenses"]}
    candidates={(c,b):[] for c in CATEGORIES for b in BANDS}
    for a in data["annotations"]:
        if not eligible(a,images,cats):continue
        band=absolute_band(fraction(a,images))
        if band is not None:candidates[cats[a["category_id"]],band].append(a)
    diagnostic["absoluteInventory"]=counts(candidates)
    selected=match_slots(candidates)
    diagnostic["absoluteMatchedSlots"]=len(selected)
    diagnostic["absoluteUnmatchedSlots"]=[c+"/"+b for c,b in candidates if (c,b) not in selected]
    diagnostic["sizeProtocol"]=ABSOLUTE
    if len(selected)!=len(candidates) and allow_relative:
        # No model has been loaded. Same eligibility and global area bounds;
        # replace absolute strata by category-specific rank tertiles.
        relative={(c,b):[] for c in CATEGORIES for b in BANDS}
        bounds={}
        for c in CATEGORIES:
            by_image={}
            for a in sorted((a for b in BANDS for a in candidates[c,b]),key=lambda a:(rank(a),a["id"])):
                by_image.setdefault(a["image_id"],a)
            cohort=sorted(by_image.values(),key=lambda a:(fraction(a,images),rank(a),a["id"]))
            n=len(cohort)
            for i,band in enumerate(BANDS):
                rows=cohort[n*i//3:n*(i+1)//3]
                relative[c,band]=rows
                bounds[c+"/"+band]={"count":len(rows),"minFraction":fraction(rows[0],images) if rows else None,
                                    "maxFraction":fraction(rows[-1],images) if rows else None}
        diagnostic["relativeInventory"]=counts(relative)
        diagnostic["relativeBounds"]=bounds
        selected=match_slots(relative)
        diagnostic["sizeProtocol"]=RELATIVE
        diagnostic["relativeMatchedSlots"]=len(selected)
        diagnostic["relativeUnmatchedSlots"]=[c+"/"+b for c,b in relative if (c,b) not in selected]
    require(len(selected)==len(candidates),"No distinct eligible target for "+", ".join(c+"/"+b for c,b in candidates if (c,b) not in selected))
    result=[]
    for c in CATEGORIES:
        for b in BANDS:
            a=selected[c,b];im=images[a["image_id"]]
            result.append((c,b,a,im,licenses[im["license"]]))
    require(len({a["image_id"] for c,b,a,im,lic in result})==18,"Repeated image assignment")
    diagnostic["selected"]=[{"category":c,"sizeBand":b,"annotationId":a["id"],"imageId":im["id"],
                            "maskFraction":fraction(a,images),"absoluteSizeBand":absolute_band(fraction(a,images))}
                            for c,b,a,im,lic in result]
    return result

def actual_inventory(data,archive,files,diagnostic):
    """Validate actual raster area and source headers before assigning any slot."""
    images={x["id"]:x for x in data["images"]}
    cats={x["id"]:x["name"] for x in data["categories"]}
    checked={};accepted=[];rejected=Counter()
    diagnostic["sourceImageCount"]=len(images)
    diagnostic["sourceAnnotationCount"]=len(data["annotations"])
    for a in data["annotations"]:
        if not eligible(a,images,cats):continue
        im=images[a["image_id"]];w,h=im["width"],im["height"]
        if im["id"] not in checked:
            try:
                raw=read_image(archive,files,im["file_name"])
                with Image.open(io.BytesIO(raw)) as original:
                    require(original.format=="JPEG" and original.size==(w,h) and original.getexif().get(274,1)==1,
                            "COCO orientation/dimension mismatch")
                checked[im["id"]]=True
            except Exception:
                checked[im["id"]]=False
        if not checked[im["id"]]:
            rejected["imageHeader"]+=1;continue
        try:
            seg=a["segmentation"]
            require(all(isinstance(poly,list) and len(poly)>=6 and len(poly)%2==0
                        and np.isfinite(np.asarray(poly,dtype=np.float64)).all() for poly in seg),"Invalid polygon")
            rle=cm.merge(cm.frPyObjects(seg,h,w))
            area=int(cm.area(rle))
            require(area>=64 and w*h-area>=64 and absolute_band(area/(w*h)) is not None,"Mask outside fixed global bounds")
        except Exception:
            rejected["rasterEligibility"]+=1;continue
        accepted.append(dict(a,_rasterArea=area))
    diagnostic.update(eligibleAnnotations=len(accepted),eligibleDistinctImages=len({a["image_id"] for a in accepted}),
                      checkedImageHeaders=len(checked),rejected=dict(rejected))
    return dict(data,annotations=accepted)

def verify_archive(path,expected_size,expected_sha):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size==expected_size,"Archive size or path mismatch")
    with path.open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest()==expected_sha,"Archive SHA-256 mismatch")

def image_inventory(archive,expected_names):
    members=archive.infolist()
    require(len(members)<=5001,"Unexpected ZIP member count")
    files={}
    for member in members:
        if member.is_dir():
            require(member.filename=="val2017/","Unexpected directory")
            continue
        require(re.fullmatch(r"val2017/[0-9]{12}\.jpg",member.filename) is not None,"Unexpected ZIP member path")
        require(member.filename not in files,"Duplicate ZIP member")
        require(stat.S_IFMT(member.external_attr>>16) in (0,stat.S_IFREG),"Nonregular ZIP member")
        require(0<member.file_size<=16*1024*1024 and not member.flag_bits&1,"Invalid image ZIP member")
        files[member.filename]=member
    require(set(files)=={"val2017/"+name for name in expected_names},"Image archive inventory mismatch")
    return files

def read_image(archive,files,name):
    require(re.fullmatch(r"[0-9]{12}\.jpg",name) is not None,"Unsafe image filename")
    member=files.get("val2017/"+name)
    require(member is not None,"Missing selected image")
    with archive.open(member) as stream:
        raw=stream.read(16*1024*1024+1)
    require(len(raw)==member.file_size and 0<len(raw)<=16*1024*1024,"Image size mismatch")
    return raw

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("archive",type=Path);p.add_argument("image_archive",type=Path);p.add_argument("output",type=Path);a=p.parse_args()
    verify_archive(a.archive,ANNOTATION_ARCHIVE_BYTES,ARCHIVE_SHA)
    verify_archive(a.image_archive,IMAGE_ARCHIVE_BYTES,IMAGE_ARCHIVE_SHA)
    with zipfile.ZipFile(a.archive) as z:
        member=z.getinfo("annotations/instances_val2017.json")
        require(member.file_size<=50_000_000,"Annotation size limit")
        data=json.loads(z.read(member))
    require(len(data["images"])==5000 and len({im["file_name"] for im in data["images"]})==5000,"Unexpected val inventory")
    out=a.output;out.mkdir(parents=True,exist_ok=False)
    diagnostic={"status":"FAIL","version":VERSION,"selectionSeed":SEED}
    def save_diagnostic():
        raw=(json.dumps(diagnostic,indent=2,sort_keys=True,allow_nan=False)+"\n").encode()
        (out/"selection.json").write_bytes(raw)
        print("COCO_SELECTION",json.dumps(diagnostic,allow_nan=False),flush=True)
        return sha(raw)
    (out/"images").mkdir();(out/"masks").mkdir()
    manifest={"version":VERSION,"archiveSha256":ARCHIVE_SHA,
              "imageArchiveSha256":IMAGE_ARCHIVE_SHA,"mirrorRevision":MIRROR_REVISION,
              "source":"https://cocodataset.org/#download","terms":"https://cocodataset.org/#termsofuse",
              "annotationLicense":"CC BY 4.0","selectionSeed":SEED,"independentObservationVerified":False,
              "purpose":"PUBLIC_EXTERNAL_INSTANCE_MASK_BENCHMARK","images":[]}
    seen=set()
    with zipfile.ZipFile(a.image_archive) as images:
        try:
            files=image_inventory(images,{im["file_name"] for im in data["images"]})
            eligible_data=actual_inventory(data,images,files,diagnostic)
            rows=select(eligible_data,diagnostic,allow_relative=True)
        except Exception as exc:
            diagnostic["error"]=str(exc);save_diagnostic();raise
        diagnostic["status"]="SELECTION_PASS"
        manifest["sizeProtocol"]=diagnostic["sizeProtocol"]
        manifest["selectionSha256"]=save_diagnostic()
        for n,(cat,band,ann,im,lic) in enumerate(rows,1):
            key=f"C{n:03}";raw=read_image(images,files,im["file_name"]);h,w=im["height"],im["width"]
            with Image.open(io.BytesIO(raw)) as original:
                require(original.format=="JPEG" and original.size==(w,h) and original.getexif().get(274,1)==1,"COCO orientation/dimension mismatch")
            img=import_image(raw);require((img["width"],img["height"])==(w,h),"Canonical dimensions changed")
            png=img["canonical"];require(sha(png) not in seen,"Duplicate canonical photo");seen.add(sha(png))
            gt=cm.decode(cm.merge(cm.frPyObjects(ann["segmentation"],h,w))).astype(np.uint8)
            require(gt.shape==(h,w) and np.isin(gt,[0,1]).all() and gt.sum()>=64 and (gt==0).sum()>=64,"Invalid instance mask")
            frac=float(gt.mean());require(int(gt.sum())==ann["_rasterArea"],"Raster area changed after selection")
            actual_band=absolute_band(frac);require(actual_band is not None,"Global area stratum mismatch")
            require(manifest["sizeProtocol"]!=ABSOLUTE or actual_band==band,"Absolute stratum mismatch")
            stream=io.BytesIO();Image.fromarray(gt*255).save(stream,format="PNG");mask=stream.getvalue()
            name=key+".png";(out/"images"/name).write_bytes(png);(out/"masks"/name).write_bytes(mask)
            manifest["images"].append({"id":key,"imageId":im["id"],"annotationId":ann["id"],"category":cat,
              "sizeBand":band,"absoluteSizeBand":actual_band,"maskFraction":frac,"publishedArea":ann["area"],"image":name,"mask":name,"imageSha256":sha(png),"canonicalSha256":sha(png),
              "maskSha256":sha(mask),"originalImageSha256":sha(raw),"source":im["coco_url"],"flickrSource":im.get("flickr_url"),
              "license":lic,"width":w,"height":h,"points":prompts(gt),"referenceMethod":"PUBLISHED_COCO_INSTANCE"})
    require(len(seen)==18,"Incomplete photo inventory")
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False)+"\n")
    print("COCO_FREEZE",sha((out/"manifest.json").read_bytes()),dict(Counter(x["category"] for x in manifest["images"])),flush=True)

if __name__=="__main__":main()
