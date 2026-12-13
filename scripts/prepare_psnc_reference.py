"""Deterministic external-reference preparation from PSNC CC BY 4.0 archive.
No model-generated references or claim of independent subject-level review.
"""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

import cv2
import numpy as np
from PIL import Image, ImageOps
from backend.studio.images import import_image
from scripts.qualify_ai_reference import PUBLIC_GROUPS, PUBLIC_VERSION, PUBLIC_STRATA, PUBLIC_COHORTS, require, sha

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


def grayscale_evidence(mask):
    """Retain actual scalar values, not a guessed encoding, for each public pair."""
    result={"mode":mask.mode,"format":mask.format,"size":list(mask.size),
            "orientation":mask.getexif().get(274,1)}
    if mask.mode in ("1","L","I","I;16","I;16B","I;16L"):
        a=np.asarray(mask)
        values,counts=np.unique(a,return_counts=True)
        result.update(levelCount=len(values),minimum=int(values[0]),maximum=int(values[-1]),
                      mostFrequent=[{"value":int(values[i]),"pixels":int(counts[i])}
                                    for i in np.argsort(counts)[-16:][::-1]])
        if len(values)<=256:
            result["histogram"]={str(int(v)):int(n) for v,n in zip(values,counts)}
        if mask.mode=="L":
            lo=int(np.count_nonzero(a>=32));hi=int(np.count_nonzero(a>=224))
            result.update(areaAt32=lo,areaAt128=int(np.count_nonzero(a>=128)),areaAt224=hi,
                          thresholdIoU=hi/lo if lo else None)
    return result


def near_binary_boundary(a):
    """PSNC-only derived 8-bit mask policy; fixed before evaluating any model.
    Two strong endpoints, stable foreground, uncertainty near the contour only.
    This is not recovery of arbitrary multiclass or soft segmentation labels.
    """
    require(a.dtype==np.uint8 and a.ndim==2 and a.min()==0 and a.max()==255,
            "Derived mask requires black and white endpoints")
    lo=(a>=32);hi=(a>=224);middle=(a>=128).astype(np.uint8)
    lower=int(lo.sum());upper=int(hi.sum())
    require(upper>=25 and int((~lo).sum())>=25,"Insufficient confident foreground/background")
    require(upper/lower>=.95,"Unstable threshold IoU below 0.95")
    boundary=cv2.morphologyEx(middle,cv2.MORPH_GRADIENT,np.ones((3,3),np.uint8))
    near=cv2.dilate(boundary,np.ones((5,5),np.uint8)).astype(bool)
    require(not np.any((lo & ~hi) & ~near),"Uncertain pixels outside contour band")
    return middle


def binary_mask(mask,*,allow_public_boundary=False):
    """Exact binary by default; explicitly enabled bounded public derivation only."""
    require(mask.format=="PNG" and getattr(mask,"n_frames",1)==1,"Expected single PNG mask")
    if mask.mode in ("1","L","I","I;16","I;16B","I;16L"):
        a=np.asarray(mask)
        levels=np.unique(a)
        if len(levels)==2 and levels[0]==0 and levels[1]>0:
            return (a!=0).astype(np.uint8),"scalar-0-"+str(int(levels[1]))
        if allow_public_boundary and mask.mode=="L":
            return near_binary_boundary(a),"psnc-derived-L128-IoU95-contour"
        raise ValueError("Not two-level zero-background mask")
    require(mask.mode in ("RGB","RGBA","LA","P"),"Unsupported mask mode")
    rgba=np.asarray(mask.convert("RGBA"))
    alpha=rgba[:,:,3]
    levels=np.unique(alpha)
    if len(levels)>1:
        require(list(levels)==[0,255],"Nonbinary alpha mask")
        foreground=rgba[:,:,:3][alpha==255]
        require(np.all(foreground==foreground[0]),"Multiple opaque foreground colours")
        return (alpha==255).astype(np.uint8),"alpha-0-255"
    require(list(levels)==[255],"Transparent empty mask")
    rgb=rgba[:,:,:3]
    nonzero=np.any(rgb!=0,axis=2)
    require(nonzero.any() and not nonzero.all(),"Missing black background or foreground")
    foreground=rgb[nonzero]
    require(np.all(foreground==foreground[0]),"Nonbinary colour mask")
    return nonzero.astype(np.uint8),"black-rgb-"+",".join(str(int(v)) for v in foreground[0])


def align(image,mask,*,allow_public_boundary=False):
    """Require dimension evidence for nonidentity orientation; no guessed flips."""
    orientation=image.getexif().get(274,1)
    require(orientation in range(1,9) and mask.getexif().get(274,1)==1,"Unsupported EXIF")
    data,encoding=binary_mask(mask,allow_public_boundary=allow_public_boundary)
    oriented=ImageOps.exif_transpose(image)
    if orientation==1:
        require(image.size==mask.size,"Mask size mismatch")
        mode="identity"
    elif image.size!=oriented.size and mask.size==oriented.size:
        mode="mask-already-display-oriented"
    elif image.size!=oriented.size and mask.size==image.size:
        operation={5:Image.Transpose.TRANSPOSE,6:Image.Transpose.ROTATE_270,
                   7:Image.Transpose.TRANSVERSE,8:Image.Transpose.ROTATE_90}[orientation]
        data=np.array(Image.fromarray(data).transpose(operation))
        mode="shared-raw-coordinate-transform"
    else:
        raise ValueError("Ambiguous orientation or mask dimensions")
    require(data.shape==(oriented.height,oriented.width),"Aligned shape mismatch")
    return oriented,data,encoding,mode


def pair(image_bytes,mask_bytes,*,allow_public_boundary=False):
    with Image.open(io.BytesIO(image_bytes)) as image, Image.open(io.BytesIO(mask_bytes)) as mask:
        require(image.width*image.height<=60_000_000 and mask.width*mask.height<=60_000_000,"Pixel budget")
        require(image.format in ("JPEG","PNG") and getattr(image,"n_frames",1)==1,"Unsupported image format")
        image,mask,encoding,orientation=align(image,mask,allow_public_boundary=allow_public_boundary)
        image=image.convert("RGB")
        image.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        mask=cv2.resize(mask,image.size,interpolation=cv2.INTER_NEAREST)
        n,labels,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=8)
        require(n>1,"Empty mask after resize")
        largest=1+int(np.argmax(stats[1:,cv2.CC_STAT_AREA]))
        target=(labels==largest).astype(np.uint8)
        require(target.sum()>=25 and (target==0).sum()>=25,"Tiny or full mask")
        stream=io.BytesIO();image.save(stream,format="PNG")
        png=import_image(stream.getvalue())["canonical"]
        stream=io.BytesIO();Image.fromarray(target*255).save(stream,format="PNG")
        return png,stream.getvalue(),float(target.mean()),prompts(target),encoding,orientation


def target_type(path):
    category=PurePosixPath(path).parts[-3].casefold()
    require(category in ("disease_segmentation","leaves_segmentation"),"Unknown public target")
    return "LESION" if category=="disease_segmentation" else "LEAF"


def select_mixed(candidates):
    """V3: fixed 32 lesion + 18 leaf, separate area-ranked strata.
    Identical mask gates; quotas fixed from V2 inventory before any inference.
    """
    result=[]
    for target,counts in PUBLIC_STRATA.items():
        count=PUBLIC_COHORTS[target]
        cohort=sorted((c for c in candidates if target_type(c[1])==target),key=lambda c:(c[0],c[1]))
        require(len(cohort)>=count,"Insufficient eligible "+target+" references: "+str(len(cohort))+"/"+str(count))
        groups=[g for g,n in zip(PUBLIC_GROUPS,counts) for _ in range(n)]
        for j,group in enumerate(groups):
            result.append((cohort[(2*j+1)*len(cohort)//(2*count)],group,target))
    return result


def inventory(z,diagnostic):
    infos=z.infolist()
    require(len(infos)<=5000 and sum(i.file_size for i in infos)<=4_000_000_000,"Archive bounds")
    diagnostic["inventory"]=[{"path":i.filename,"bytes":i.file_size,"compressedBytes":i.compress_size,
                               "directory":i.is_dir(),"crc32":f"{i.CRC:08x}"} for i in infos]
    names={i.filename:i for i in infos if not i.is_dir()}
    require(len(names)==sum(not i.is_dir() for i in infos),"Duplicate archive member")
    images={}; masks={}; ambiguous=set()
    for name in sorted(names):
        path=PurePosixPath(name)
        require(not path.is_absolute() and ".." not in path.parts and "\\" not in name,"Unsafe archive member")
        if len(path.parts)<4 or path.parts[-3].casefold() not in ("disease_segmentation","leaves_segmentation"):
            continue
        category=path.parent.name.casefold()
        if category not in ("images","masks"):
            continue
        if path.suffix.casefold() not in ((".jpg",".jpeg",".png") if category=="images" else (".png",)):
            continue
        key=(str(path.parent.parent).casefold(),path.stem.casefold())
        dest=images if category=="images" else masks
        if key in dest:
            ambiguous.add(key)
        else:
            dest[key]=name
    diagnostic.update(imageCount=len(images),maskCount=len(masks),
        ambiguousKeys=[list(k) for k in sorted(ambiguous)],
        unmatchedImages=[images[k] for k in sorted(images.keys()-masks.keys())],
        unmatchedMasks=[masks[k] for k in sorted(masks.keys()-images.keys())])
    pairs=[(images[k],masks[k]) for k in sorted((images.keys()&masks.keys())-ambiguous)]
    diagnostic["matchedPairs"]=len(pairs)
    pairs.sort(key=lambda pair:(target_type(pair[0])!="LESION",pair[0]))
    diagnostic["matchedByTarget"]=dict(Counter(target_type(i) for i,m in pairs))
    return names,pairs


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
    diagnostic={"status":"FAIL","archiveSha256":archive_sha,"eligible":0,"selected":0,"rejected":rejected,"maskEvidence":[]}
    def save_diagnostic():
        diagnostic["eligible"]=len(candidates)
        diagnostic["eligibleByTarget"]=dict(Counter(target_type(c[1]) for c in candidates))
        diagnostic["rejectionCounts"]=dict(Counter(r["reason"] for r in rejected))
        diagnostic["encodingCounts"]=dict(Counter(c[-2] for c in candidates))
        diagnostic["orientationCounts"]=dict(Counter(c[-1] for c in candidates))
        (a.output/"selection.json").write_text(json.dumps(diagnostic,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print("PSNC_SELECTION",json.dumps({k:v for k,v in diagnostic.items()
              if k not in ("inventory","rejected","unmatchedImages","unmatchedMasks","maskEvidence")}),flush=True)
    try:
        with zipfile.ZipFile(a.archive) as z:
            names,pairs=inventory(z,diagnostic)
            for i,m in pairs:
                detail={"image":i,"mask":m,"targetType":target_type(i)}
                try:
                    require(max(names[i].file_size,names[m].file_size)<=50*1024*1024,"Member size limit")
                    ir,mr=z.read(i),z.read(m)
                    with Image.open(io.BytesIO(ir)) as im, Image.open(io.BytesIO(mr)) as mk:
                        detail.update(imageSize=list(im.size),maskSize=list(mk.size),
                                      imageOrientation=im.getexif().get(274,1),maskMode=mk.mode)
                        require(mk.width*mk.height<=60_000_000,"Mask pixel budget")
                        evidence=grayscale_evidence(mk)
                        diagnostic["maskEvidence"].append({"path":m,**evidence})
                        detail["maskOrientation"]=evidence["orientation"]
                        detail["maskLevelCount"]=evidence.get("levelCount")
                    png,mask,area,points,encoding,orientation=pair(ir,mr,allow_public_boundary=True)
                    raw_sha,canonical_sha=sha(ir),sha(png)
                    require(raw_sha not in raw_seen and canonical_sha not in seen,"Duplicate image")
                    raw_seen.add(raw_sha);seen.add(canonical_sha)
                    candidates.append((area,i,m,raw_sha,sha(mr),canonical_sha,png,mask,points,encoding,orientation))
                except Exception as exc:
                    rejected.append(dict(detail,reason=str(exc)))
        chosen=select_mixed(candidates)
    except Exception as exc:
        diagnostic["error"]=str(exc)
        save_diagnostic()
        raise
    rows=[]
    for j,(candidate,group,target) in enumerate(chosen):
        area,i,m,raw_sha,mask_sha,canonical_sha,png,mask,points,encoding,orientation=candidate
        key=f"P{j+1:03}"; name=key+".png"
        (a.output/"images"/name).write_bytes(png)
        (a.output/"masks"/name).write_bytes(mask)
        rows.append({"id":key,"group":group,"targetType":target,"observationId":"published-image-"+raw_sha,
                     "target":"largest connected "+("visible disease region" if target=="LESION" else "visible leaf region")+" in resized published mask",
                     "referenceAuthor":"PSNC / Institute of Plant Protection dataset contributors",
                     "referenceMethod":"PUBLISHED_MASK_DERIVED_COMPONENT","source":DOI,"rights":"CC BY 4.0",
                     "originalImagePath":i,"originalMaskPath":m,"originalImageSha256":raw_sha,
                     "originalMaskSha256":mask_sha,"image":name,"imageSha256":canonical_sha,
                     "canonicalSha256":canonical_sha,"mask":name,"maskSha256":sha(mask),
                     "maskFraction":area,"points":points,"maskEncoding":encoding,"orientationPolicy":orientation})
    manifest={"version":PUBLIC_VERSION,"purpose":"PUBLIC_EXTERNAL_MASK_BENCHMARK","cohorts":PUBLIC_COHORTS,
              "datasetDOI":DOI,"datasetVersion":"0.1.0","archiveSha256":archive_sha,
              "license":"https://creativecommons.org/licenses/by/4.0/",
              "derivation":"Dimension-evidenced EXIF alignment; exact binary or bounded PSNC L128 (IoU@32/224 >= .95 and uncertain contour band); RGB Lanczos <=1024; nearest binary mask; largest 8-connected component; separate lesion and leaf area rank sampling; fixed oracle prompts",
              "independentObservationVerified":False,"images":rows}
    (a.output/"manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    diagnostic.update(status="PASS",selected=len(rows),selectedByTarget=dict(Counter(r["targetType"] for r in rows)))
    save_diagnostic()
    print("PUBLIC_REFERENCE_SELECTED",len(rows),"ELIGIBLE",len(candidates),"REJECTED",len(rejected),flush=True)


if __name__=="__main__":
    main()
