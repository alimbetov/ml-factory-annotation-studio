"""User-box ROI inference, original canonical coordinates and immutable identity."""
import io
import math
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from .geometry import coco_stats
from .images import digest,import_image
from .segmentation import ImageIdentity,Prompts,Proposal


def crop_input(identity,png,prompts):
    prompts.arrays(identity)
    if prompts.box is None or digest(png)!=identity.sha256:
        raise ValueError("ROI requires a box and matching canonical image")
    x0,y0,x1,y1=prompts.box
    margin=max(16,math.ceil(.25*max(x1-x0,y1-y0)))
    roi=(max(0,math.floor(x0)-margin),max(0,math.floor(y0)-margin),
         min(identity.width,math.ceil(x1)+margin),min(identity.height,math.ceil(y1)+margin))
    l,t,r,b=roi
    if (r-l)*(b-t)>12_000_000:
        raise ValueError("ROI exceeds 12 megapixels")
    points=[];excluded=[]
    for x,y,label in prompts.points:
        if l<=x<r and t<=y<b:
            points.append((x-l,y-t,label))
        elif label==1:
            raise ValueError("Positive point outside ROI; enlarge the box")
        else:
            excluded.append([x,y,label])
    with Image.open(io.BytesIO(png)) as im:
        if im.size!=(identity.width,identity.height):raise ValueError("Canonical dimensions mismatch")
        stream=io.BytesIO();im.crop(roi).save(stream,format="PNG")
    raw=import_image(stream.getvalue())["canonical"]
    local=ImageIdentity(identity.asset_id+"-roi",digest(raw),identity.revision,r-l,b-t)
    local_prompts=Prompts(tuple(points),(x0-l,y0-t,x1-l,y1-t))
    local_prompts.arrays(local)
    evidence={"policy":"USER_BOX_ROI_1","xyxy":list(roi),"cropSha256":local.sha256,
              "excludedNegativePoints":excluded}
    return local,raw,local_prompts,evidence


def restore_proposal(proposal,local,identity,prompts,evidence):
    if proposal.image!=local:raise ValueError("ROI proposal identity mismatch")
    l,t,r,b=evidence["xyxy"]
    if not (0<=l<r<=identity.width and 0<=t<b<=identity.height and
            (r-l,b-t)==(local.width,local.height) and evidence["cropSha256"]==local.sha256):
        raise ValueError("ROI mapping mismatch")
    mask=cm.decode(coco_stats(proposal.object(),local.width,local.height)["rle"])
    restored=np.zeros((identity.height,identity.width),dtype=np.uint8)
    restored[t:b,l:r]=mask
    prompts.arrays(identity)
    if any(int(restored[int(y),int(x)])!=label for x,y,label in prompts.points):
        raise ValueError("ROI mask inconsistent with original points; adjust box or annotate manually")
    return Proposal.from_mask(identity,proposal.category,restored,proposal.model,proposal.model_sha256,proposal.score)
