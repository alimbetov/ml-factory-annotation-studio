"""Deterministic external-reference preparation from PSNC CC BY 4.0 archive.
No model-generated references or claim of independent subject-level review.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

import cv2
import numpy as np
from PIL import Image
from backend.studio.images import import_image
from scripts.qualify_ai_reference import PUBLIC_GROUPS, require, sha

DOI="https://doi.org/10.5281/zenodo.14707857"
MD5="ea5fa4b2b38cf9be498a20af37ceb183"


def prompts(mask):
    """Deterministic oracle fixed clicks, three of each polarity."""
    result=[]
    for step in range(6):
        label=1-step%2
        region=(mask==label).astype(np.uint8)
        dist=cv2.distanceTransform(region,cv2.DIST_L2,5)
        yy,xx=np.indices(mask.shape)
        for x,y,old in result:
            if old==label:
                dist=np.minimum(dist,np.sqrt((xx-x)**2+(yy-y)**2).astype(np.float32))
        dist[region==0]=-1
        for x,y,_ in result:
            dist[y,x]=-1
        y,x=np.unravel_index(np.argmax(dist),dist.shape)
        require(dist[y,x]>=0,"Insufficient prompt pixels")
        result.append([int(x),int(y),label])
    return result


def pair(image_bytes,mask_bytes):
    with Image.open(io.BytesIO(image_bytes)) as image, Image.open(io.BytesIO(mask_bytes)) as mask:
        require(image.width*image.height<=60_000_000 and mask.width*mask.height<=60_000_000,"Pixel budget")
        require(image.getexif().get(274,1)==1 and mask.getexif().get(274,1)==1,"Ambiguous orientation")
        require(image.size==mask.size,"Mask size mismatch")
        # Explicit derived benchmark at <=1024 pixels long edge, not raw archive evaluation.
        image=image.convert("RGB")
        mask=np.array(mask.convert("L"))
        require(set(np.unique(mask)).issubset({0,1,255}),"Nonbinary published mask")
        image.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        mask=cv2.resize((mask>0).astype(np.uint8),image.size,interpolation=cv2.INTER_NEAREST)
        n,labels,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=8)
        require(n>1,"Empty mask")
        largest=1+int(np.argmax(stats[1:,cv2.CC_STAT_AREA]))
        target=(labels==largest).astype(np.uint8)
        require(target.sum()>=25 and (target==0).sum()>=25,"Tiny or full mask")
        stream=io.BytesIO();image.save(stream,format="PNG")
        png=import_image(stream.getvalue())["canonical"]
        stream=io.BytesIO();Image.fromarray(target*255).save(stream,format="PNG")
        return png,stream.getvalue(),float(target.mean()),prompts(target)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    require(a.archive.stat().st_size<1_100_000_000,"Archive size limit")
    with a.archive.open("rb") as f:
        require(hashlib.file_digest(f,"md5").hexdigest()==MD5,"Published archive MD5 mismatch")
    with a.archive.open("rb") as f:
        archive_sha=hashlib.file_digest(f,"sha256").hexdigest()
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"images").mkdir();(a.output/"masks").mkdir()
    candidates=[]; rejected=[]; seen=set(); raw_seen=set()
    with zipfile.ZipFile(a.archive) as z:
        infos=z.infolist()
        require(len(infos)<=5000 and sum(i.file_size for i in infos)<=4_000_000_000,"Archive bounds")
        names={i.filename:i for i in infos if not i.is_dir()}
        require(len(names)==sum(not i.is_dir() for i in infos),"Duplicate archive member")
        masks={}
        images={}
        for name in sorted(names):
            path=PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or len(path.parts)<4:
                continue
            if path.parts[-3]!="disease_segmentation":
                continue
            key=(str(path.parent.parent),path.stem.casefold())
            if path.parent.name=="masks" and path.suffix.lower() in (".png",".jpg",".jpeg"):
                require(key not in masks,"Ambiguous mask name")
                masks[key]=name
            elif path.parent.name=="images" and path.suffix.lower() in (".png",".jpg",".jpeg"):
                require(key not in images,"Ambiguous image name")
                images[key]=name
        for key in sorted(images.keys() & masks.keys()):
            i,m=images[key],masks[key]
            try:
                require(max(names[i].file_size,names[m].file_size)<=50*1024*1024,"Member size limit")
                ir,mr=z.read(i),z.read(m)
                png,mask,area,points=pair(ir,mr)
                raw_sha,canonical_sha=sha(ir),sha(png)
                require(raw_sha not in raw_seen and canonical_sha not in seen,"Duplicate image")
                raw_seen.add(raw_sha);seen.add(canonical_sha)
                candidates.append((area,i,m,raw_sha,sha(mr),canonical_sha,png,mask,points))
            except Exception as exc:
                rejected.append({"image":i,"reason":str(exc)})
    require(len(candidates)>=50,"Fewer than 50 eligible public references")
    candidates.sort(key=lambda v:(v[0],v[1]))
    chosen=[candidates[(2*j+1)*len(candidates)//100] for j in range(50)]
    rows=[]
    for j,(area,i,m,raw_sha,mask_sha,canonical_sha,png,mask,points) in enumerate(chosen):
        key=f"P{j+1:03}"; name=key+".png"
        (a.output/"images"/name).write_bytes(png)
        (a.output/"masks"/name).write_bytes(mask)
        rows.append({"id":key,"group":PUBLIC_GROUPS[j//10],"observationId":"published-image-"+raw_sha,
                     "target":"largest connected visible disease region in resized published mask",
                     "referenceAuthor":"PSNC / Institute of Plant Protection dataset contributors",
                     "referenceMethod":"PUBLISHED_MASK_DERIVED_COMPONENT","source":DOI,"rights":"CC BY 4.0",
                     "originalImagePath":i,"originalMaskPath":m,"originalImageSha256":raw_sha,
                     "originalMaskSha256":mask_sha,"image":name,"imageSha256":canonical_sha,
                     "canonicalSha256":canonical_sha,"mask":name,"maskSha256":sha(mask),
                     "maskFraction":area,"points":points})
    manifest={"version":"PUBLIC_PSNC_REFERENCE_1","purpose":"PUBLIC_EXTERNAL_MASK_BENCHMARK",
              "datasetDOI":DOI,"datasetVersion":"0.1.0","archiveSha256":archive_sha,
              "license":"https://creativecommons.org/licenses/by/4.0/",
              "derivation":"RGB Lanczos <=1024; nearest binary mask; largest 8-connected component; area rank sampling; fixed oracle prompts",
              "independentObservationVerified":False,"images":rows}
    (a.output/"manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (a.output/"selection.json").write_text(json.dumps({"eligible":len(candidates),"selected":len(rows),
        "rejected":rejected,"archiveSha256":archive_sha},indent=2)+"\n",encoding="utf-8")
    print("PUBLIC_REFERENCE_SELECTED",len(rows),"ELIGIBLE",len(candidates),"REJECTED",len(rejected),flush=True)


if __name__=="__main__":
    main()
