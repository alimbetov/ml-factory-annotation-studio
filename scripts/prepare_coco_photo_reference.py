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

def rank(a):
    return hashlib.sha256(f"{SEED}:{a['image_id']}:{a['id']}".encode()).digest()

def select(data):
    images={x["id"]:x for x in data["images"]}
    cats={x["id"]:x["name"] for x in data["categories"]}
    licenses={x["id"]:x for x in data["licenses"]}
    candidates={(c,b):[] for c in CATEGORIES for b in BANDS}
    for a in data["annotations"]:
        im=images[a["image_id"]];c=cats[a["category_id"]]
        if c not in CATEGORIES or im["license"] not in LICENSES or a["iscrowd"]!=0:
            continue
        if not isinstance(a.get("segmentation"),list) or not a["segmentation"]:continue
        w,h=im["width"],im["height"]
        if not (0<w<=1600 and 0<h<=1600 and a["area"]>=64):continue
        frac=a["area"]/(w*h)
        for b,(lo,hi) in BANDS.items():
            if lo<=frac<hi:candidates[c,b].append(a)
    # Lowest availability first prevents needless collisions; all quotas fixed.
    selected=[];seen=set()
    for (c,b),rows in sorted(candidates.items(),key=lambda pair:(len(pair[1]),pair[0])):
        a=next((a for a in sorted(rows,key=rank) if a["image_id"] not in seen),None)
        require(a is not None,"No distinct eligible target for "+c+"/"+b)
        seen.add(a["image_id"])
        selected.append((c,b,a,images[a["image_id"]],licenses[images[a["image_id"]]["license"]]))
    return sorted(selected,key=lambda x:(CATEGORIES.index(x[0]),list(BANDS).index(x[1])))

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
    rows=select(data);out=a.output;out.mkdir(parents=True,exist_ok=False)
    (out/"images").mkdir();(out/"masks").mkdir()
    manifest={"version":"PUBLIC_COCO_PHOTO_REFERENCE_1","archiveSha256":ARCHIVE_SHA,
              "imageArchiveSha256":IMAGE_ARCHIVE_SHA,"mirrorRevision":MIRROR_REVISION,
              "source":"https://cocodataset.org/#download","terms":"https://cocodataset.org/#termsofuse",
              "annotationLicense":"CC BY 4.0","selectionSeed":SEED,"independentObservationVerified":False,
              "purpose":"PUBLIC_EXTERNAL_INSTANCE_MASK_BENCHMARK","images":[]}
    seen=set()
    with zipfile.ZipFile(a.image_archive) as images:
        files=image_inventory(images,{im["file_name"] for im in data["images"]})
        for n,(cat,band,ann,im,lic) in enumerate(rows,1):
            key=f"C{n:03}";raw=read_image(images,files,im["file_name"]);h,w=im["height"],im["width"]
            with Image.open(io.BytesIO(raw)) as original:
                require(original.format=="JPEG" and original.size==(w,h) and original.getexif().get(274,1)==1,"COCO orientation/dimension mismatch")
            img=import_image(raw);require((img["width"],img["height"])==(w,h),"Canonical dimensions changed")
            png=img["canonical"];require(sha(png) not in seen,"Duplicate canonical photo");seen.add(sha(png))
            gt=cm.decode(cm.merge(cm.frPyObjects(ann["segmentation"],h,w))).astype(np.uint8)
            require(gt.shape==(h,w) and np.isin(gt,[0,1]).all() and gt.sum()>=64 and (gt==0).sum()>=64,"Invalid instance mask")
            frac=float(gt.mean());lo,hi=BANDS[band];require(lo<=frac<hi,"Raster area stratum mismatch")
            stream=io.BytesIO();Image.fromarray(gt*255).save(stream,format="PNG");mask=stream.getvalue()
            name=key+".png";(out/"images"/name).write_bytes(png);(out/"masks"/name).write_bytes(mask)
            manifest["images"].append({"id":key,"imageId":im["id"],"annotationId":ann["id"],"category":cat,
              "sizeBand":band,"maskFraction":frac,"image":name,"mask":name,"imageSha256":sha(png),"canonicalSha256":sha(png),
              "maskSha256":sha(mask),"originalImageSha256":sha(raw),"source":im["coco_url"],"flickrSource":im.get("flickr_url"),
              "license":lic,"width":w,"height":h,"points":prompts(gt),"referenceMethod":"PUBLISHED_COCO_INSTANCE"})
    require(len(seen)==18,"Incomplete photo inventory")
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False)+"\n")
    print("COCO_FREEZE",sha((out/"manifest.json").read_bytes()),dict(Counter(x["category"] for x in manifest["images"])),flush=True)

if __name__=="__main__":main()
