"""Per-instance advisory photometric diagnostics, not biological approval."""
import io
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from .geometry import coco_stats

POLICY="VISIBILITY_ADVISORY_V1"

def inspect_visibility(before,after,objects,w,h):
    if w*h>12_000_000 or w*h*len(objects)>120_000_000:
        return {"policy":POLICY,"status":"NOT_MEASURED","warnings":["Visibility measurement budget exceeded"],"instances":[]}
    def load(png):
        with Image.open(io.BytesIO(png)) as im:
            if im.size!=(w,h):raise ValueError("Visibility dimensions mismatch")
            return np.asarray(im.convert("RGB"),dtype=np.float32)
    a,b=load(before),load(after)
    luma=lambda x:x[:,:,0]*.299+x[:,:,1]*.587+x[:,:,2]*.114
    aa,bb=luma(a),luma(b)
    rows=[];warnings=[]
    for obj in objects:
        stats=coco_stats(obj,w,h)
        m=cm.decode(stats["rle"]).astype(bool)
        x,y,bw,bh=map(int,stats["bbox"])
        x0,y0=max(0,x-3),max(0,y-3);x1,y1=min(w,x+bw+3),min(h,y+bh+3)
        region=m[y0:y1,x0:x1];u=aa[y0:y1,x0:x1];v=bb[y0:y1,x0:x1]
        def metrics(l):
            p=l[region];bg=l[~region]
            dx=np.abs(np.diff(l,axis=1))[region[:,1:]&region[:,:-1]]
            dy=np.abs(np.diff(l,axis=0))[region[1:,:]&region[:-1,:]]
            edge=float((dx.sum()+dy.sum())/(dx.size+dy.size)) if dx.size+dy.size else None
            return {"contrast":float(abs(p.mean()-bg.mean())) if bg.size else None,
                    "texture":edge,"clippedFraction":float(((p<=5)|(p>=250)).mean())}
        old,new=metrics(u),metrics(v)
        delta=float(np.abs(a[m]-b[m]).mean())
        flags=[]
        if old["contrast"] is not None and old["contrast"]>=10 and new["contrast"]<.5*old["contrast"]:flags.append("LOCAL_CONTRAST_LOSS")
        if old["texture"] is not None and old["texture"]>=3 and new["texture"]<.5*old["texture"]:flags.append("TEXTURE_LOSS")
        if new["clippedFraction"]-old["clippedFraction"]>.15:flags.append("EXPOSURE_CLIPPING")
        if delta>35:flags.append("COLOR_CHANGE")
        warnings.extend(obj["id"]+":"+f for f in flags)
        rows.append({"instanceId":obj["id"],"before":old,"after":new,"meanAbsoluteRgbChange":delta,"warnings":flags})
    return {"policy":POLICY,"status":"REVIEW_REQUIRED" if warnings else "NO_WARNING","warnings":warnings,"instances":rows}
