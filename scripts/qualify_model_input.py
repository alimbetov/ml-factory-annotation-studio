"""Independent RGB and mask resize reference preflight; never authorizes training.

Explicit stretch-to-size reference only, not an actual framework/model adapter.
No dataset modification. Use the actual model's preprocessing for final acceptance.
"""
import argparse
import io
import json
from pathlib import Path
import zipfile
import numpy as np
from PIL import Image
from pycocotools.coco import COCO
from scripts.audit_dataset_leakage import audit_archive,strict

def validate_target(width,height,minimum_side):
    if type(width) is not int or type(height) is not int or not 1<=width<=4096 or not 1<=height<=4096 or width*height>12_000_000:
        raise ValueError("Invalid model target dimensions")
    if type(minimum_side) is not int or not 1<=minimum_side<=1024:
        raise ValueError("Invalid model minimum side")

def mask_qc(mask,width,height,minimum_side):
    import cv2
    validate_target(width,height,minimum_side)
    mask=np.ascontiguousarray(mask,dtype=np.uint8)
    if mask.ndim!=2 or not mask.any() or mask.max()>1:
        raise ValueError("Invalid binary reference mask")
    sh,sw=mask.shape
    # Explicit nearest pixel center mapping. No image interpolation on labels.
    xs=np.minimum(sw-1,np.floor((np.arange(width)+.5)*sw/width).astype(int))
    ys=np.minimum(sh-1,np.floor((np.arange(height)+.5)*sh/height).astype(int))
    resized=np.ascontiguousarray(mask[np.ix_(ys,xs)])
    n,labels=cv2.connectedComponents(mask,connectivity=8)
    projected=labels[np.ix_(ys,xs)]
    survived=set(np.unique(projected))-{0}
    lost=(n-1)-len(survived)
    out_n,_=cv2.connectedComponents(resized,connectivity=8)
    def holes(m):
        n,_=cv2.connectedComponents(np.pad(1-m,1,constant_values=1),connectivity=4)
        return n-2
    before_holes,after_holes=holes(mask),holes(resized)
    yy,xx=np.nonzero(resized)
    side=min(int(xx.max()-xx.min()+1),int(yy.max()-yy.min()+1)) if len(xx) else 0
    issues=[]
    if not resized.any():issues.append("INSTANCE_LOST")
    if lost:issues.append("COMPONENT_LOST")
    if out_n!=n:issues.append("COMPONENT_COUNT_CHANGED")
    if before_holes!=after_holes:issues.append("HOLE_COUNT_CHANGED")
    if side<minimum_side:issues.append("BELOW_MINIMUM_MODEL_BBOX_SIDE")
    return {"sourceArea":int(mask.sum()),"outputArea":int(resized.sum()),"sourceComponents":n-1,
            "outputComponents":out_n-1,"lostSourceComponents":lost,
            "sourceHoles":before_holes,"outputHoles":after_holes,"outputMinBBoxSide":side,"issues":issues}

def qualify(archive,width,height,minimum_side,observations):
    validate_target(width,height,minimum_side)
    audit=audit_archive(archive,observation_manifest=observations,require_observations=True)
    if audit["status"]=="FAIL":
        return {"status":"FAIL","archiveAudit":audit,"trainingAuthorized":False}
    rows=[];image_issues=[]
    with zipfile.ZipFile(archive) as z:
        coco=COCO();coco.dataset=strict(z.read("instances.json"));coco.createIndex()
        for image in coco.imgs.values():
            with Image.open(io.BytesIO(z.read(image["file_name"]))) as im:
                if im.mode!="RGB":
                    image_issues.append({"imageId":image["id"],"mode":im.mode,"issue":"EXPLICIT_RGB_POLICY_REQUIRED"})
                else:
                    result=im.resize((width,height),Image.Resampling.BILINEAR)
                    assert result.size==(width,height) and result.mode=="RGB"
            for ann in coco.loadAnns(coco.getAnnIds(imgIds=[image["id"]])):
                rows.append({"imageId":image["id"],"annotationId":ann["id"],"categoryId":ann["category_id"],
                             **mask_qc(coco.annToMask(ann),width,height,minimum_side)})
    return {"status":"PASS" if audit["status"]=="PASS" and not image_issues and not any(r["issues"] for r in rows) else "REVIEW_REQUIRED",
            "scope":"REFERENCE_STRETCH_RGB_NEAREST_NOT_MODEL_ADAPTER",
            "targetSize":[width,height],"minimumBBoxSide":minimum_side,"imageIssues":image_issues,
            "instances":rows,"archiveAudit":audit,"trainingAuthorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path);p.add_argument("report",type=Path)
    p.add_argument("--observations",type=Path,required=True)
    p.add_argument("--width",type=int,required=True);p.add_argument("--height",type=int,required=True)
    p.add_argument("--minimum-side",type=int,required=True)
    a=p.parse_args()
    try:
        if not a.observations.is_file() or a.observations.is_symlink() or a.observations.stat().st_size>1024*1024:
            raise ValueError("Observation manifest size/type")
        result=qualify(a.archive,a.width,a.height,a.minimum_side,strict(a.observations.read_bytes()))
    except Exception as exc:
        result={"status":"FAIL","error":str(exc),"trainingAuthorized":False}
    with a.report.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
    if result["status"]!="PASS":raise SystemExit(1)

if __name__=="__main__":main()
