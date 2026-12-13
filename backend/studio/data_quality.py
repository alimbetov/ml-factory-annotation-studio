"""Read-only quality diagnostics. No automated deletion or approval."""
import io
from collections import Counter
import numpy as np
from PIL import Image
from .geometry import coco_stats
from .images import digest


def image_quality(identity,png):
    if digest(png)!=identity.sha256:raise ValueError("Image hash mismatch")
    with Image.open(io.BytesIO(png)) as im:
        if im.size!=(identity.width,identity.height):raise ValueError("Image size mismatch")
        # Standardize measurement scale, not the actual image.
        im=im.convert("L");im.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        a=np.asarray(im,dtype=np.float32)
    lap=(a[1:-1,:-2]+a[1:-1,2:]+a[:-2,1:-1]+a[2:,1:-1]-4*a[1:-1,1:-1])
    return {"canonicalSha256":identity.sha256,"sourceSize":[identity.width,identity.height],
            "measurementSize":[a.shape[1],a.shape[0]],"luminanceMean":float(a.mean()),
            "luminanceStd":float(a.std()),"darkFraction":float((a<=5).mean()),
            "brightFraction":float((a>=250).mean()),
            "laplacianVariance":float(lap.var()) if lap.size else None,
            "policy":"ADVISORY_ONLY_NO_UNIVERSAL_THRESHOLD"}


def dataset_statistics(assets,*,checkpoint=lambda:None,minimum_px=8):
    if type(minimum_px) is not int or not 1<=minimum_px<=1024:raise ValueError("Invalid minimum")
    classes=Counter();small=Counter();states=Counter();sizes=Counter();groups=set()
    objects=0;asset_count=0;approved=0
    for asset in assets:
        checkpoint()
        if asset["kind"]!="CANONICAL_IMAGE":continue
        asset_count+=1
        if asset_count>10000:raise ValueError("Statistics limited to 10000 local images")
        w,h=asset["width"],asset["height"]
        states[asset["imageDisposition"]]+=1
        sizes[(w,h)]+=1
        if asset["groupId"]:groups.add(asset["groupId"])
        if asset["status"]=="APPROVED":approved+=1
        for obj in asset["objects"]:
            objects+=1
            if objects>50000:raise ValueError("Statistics limited to 50000 objects")
            category=obj["categoryId"];classes[category]+=1
            bbox=coco_stats(obj,w,h)["bbox"]
            if min(bbox[2:])<minimum_px:small[category]+=1
    return {"scope":"LOCAL_LATEST_SAVED_REVISIONS_NOT_SERVER_DATASET","images":asset_count,
            "approvedLocal":approved,"groups":len(groups),"objects":objects,"dispositions":dict(states),
            "dimensions":[{"width":w,"height":h,"images":n} for (w,h),n in sorted(sizes.items())],
            "classes":dict(classes),"smallObjectsByClass":dict(small),"minimumBBoxSidePx":minimum_px}
