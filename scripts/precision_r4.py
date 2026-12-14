"""Research-only bounded contour refinement; reference used only in evaluation."""
import hashlib
import io
from pathlib import Path
import time
import numpy as np
from PIL import Image
from scripts.ai_mask_metrics import binary,evaluate,prompt_adherence,boundary,dilate

RADIUS=3
MAX_DELTA=.10
POLICY="BOUNDARY_GRABCUT_R3_GUARDED_V1"

def labels(mask):
    import cv2
    a=np.ascontiguousarray(mask,dtype=np.uint8)
    nf,fg=cv2.connectedComponents(a,connectivity=8)
    nb,bg=cv2.connectedComponents(np.pad(1-a,1,constant_values=1),connectivity=4)
    holes=bg[1:-1,1:-1].copy()
    holes[holes==bg[0,0]]=0
    return fg,holes,nf-1,nb-2

def bijective_overlap(before,after):
    left=set(np.unique(before))-{0};right=set(np.unique(after))-{0}
    if len(left)!=len(right):return False
    both=(before>0)&(after>0)
    pairs=np.unique(np.stack((before[both],after[both]),axis=1),axis=0)
    return len(pairs)==len(left) and set(pairs[:,0])==left and set(pairs[:,1])==right

def masks_and_locks(mask,points,bounds=None):
    import cv2
    # COCO RLE decoder returns Fortran-order arrays; OpenCV in/out buffers need C order.
    a=np.ascontiguousarray(binary(mask),dtype=np.uint8)
    h,w=a.shape
    if not a.any() or a.all() or a.size>12_000_000:raise ValueError("Expected bounded foreground and background")
    if not prompt_adherence(a,points)["allMatched"]:raise ValueError("Baseline contradicts prompts")
    kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*RADIUS+1,2*RADIUS+1))
    def opened(x):
        return cv2.morphologyEx(x,cv2.MORPH_OPEN,kernel,borderType=cv2.BORDER_CONSTANT,borderValue=0)
    fg=cv2.erode(a,kernel,borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(bool)
    bg=~cv2.dilate(a,kernel,borderType=cv2.BORDER_CONSTANT,borderValue=0).astype(bool)
    # Preserve opening residuals: narrow protrusions, tips, gaps and small holes.
    fg|=(a==1)&(opened(a)==0);bg|=(a==0)&(opened(1-a)==0)
    if bounds is not None:
        l,t,r,b=bounds
        if not (0<=l<r<=w and 0<=t<b<=h):raise ValueError("Invalid ROI")
        outside=np.ones((h,w),bool);outside[t:b,l:r]=False
        if np.any(a[outside]):raise ValueError("Baseline outside ROI")
        bg|=outside
    for x,y,label in points:
        (fg if label else bg)[int(y),int(x)]=True
    if np.any(fg&bg):raise ValueError("Conflicting locks")
    return a,fg,bg

def guard(before,after,points,bounds=None):
    a,fg,bg=masks_and_locks(before,points,bounds)
    b=binary(after)
    if b.shape!=a.shape or not b.any() or b.all():return "INVALID_SHAPE_OR_EMPTY"
    if np.any(~b[fg]) or np.any(b[bg]):return "HARD_LOCK_VIOLATION"
    if int(np.count_nonzero(a!=b))/int(a.sum())>MAX_DELTA:return "PIXEL_DELTA_LIMIT"
    f0,h0,_,_=labels(a);f1,h1,_,_=labels(b)
    if not bijective_overlap(f0,f1):return "COMPONENT_TOPOLOGY"
    if not bijective_overlap(h0,h1):return "HOLE_TOPOLOGY"
    if not prompt_adherence(b,points)["allMatched"]:return "PROMPT_VIOLATION"
    return None

def propose(rgb,mask,points,bounds=None):
    import cv2
    a,fg,bg=masks_and_locks(mask,points,bounds)
    if rgb.shape!=(*a.shape,3) or rgb.dtype!=np.uint8:raise ValueError("Canonical RGB required")
    if not fg.any() or not bg.any():return a.copy(),{"status":"RETAINED","reason":"INSUFFICIENT_SEEDS"}
    seeds=np.ascontiguousarray(np.where(a,cv2.GC_PR_FGD,cv2.GC_PR_BGD),dtype=np.uint8)
    seeds[fg]=cv2.GC_FGD;seeds[bg]=cv2.GC_BGD
    cv2.setRNGSeed(1729)
    cv2.grabCut(np.ascontiguousarray(rgb),seeds,None,np.zeros((1,65),np.float64),
                np.zeros((1,65),np.float64),1,cv2.GC_INIT_WITH_MASK)
    candidate=((seeds==cv2.GC_FGD)|(seeds==cv2.GC_PR_FGD)).astype(np.uint8)
    reason=guard(a,candidate,points,bounds)
    if reason:return a.copy(),{"status":"RETAINED","reason":reason}
    if np.array_equal(a,candidate):return a.copy(),{"status":"RETAINED","reason":"UNCHANGED"}
    return candidate,{"status":"PROPOSED","reason":None}

def defect_map(reference,prediction):
    gt,pred=binary(reference),binary(prediction)
    if gt.shape!=pred.shape or not gt.any():raise ValueError("Invalid reference")
    rgb=np.zeros((*gt.shape,3),np.uint8)
    rgb[gt&pred]=(180,180,180);rgb[pred&~gt]=(230,65,55);rgb[gt&~pred]=(45,120,230)
    return rgb

def inventory(gt,pred):
    g,p=binary(gt),binary(pred)
    m=evaluate(g,p)
    _,_,gc,gh=labels(g);_,_,pc,ph=labels(p)
    m.update(referenceComponents=gc,predictedComponents=pc,referenceHoles=gh,predictedHoles=ph,
        falsePositiveBeyond2px=int(np.count_nonzero(p&~g&~dilate(boundary(g),2))),
        falseNegativeBeyond2px=int(np.count_nonzero(g&~p&~dilate(boundary(p),2))),
        referencePixels=int(g.sum()),predictedPixels=int(p.sum()))
    return m

def write_map(path,gt,pred):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    stream=io.BytesIO();Image.fromarray(defect_map(gt,pred)).save(stream,format="PNG")
    raw=stream.getvalue();path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()

def experiment(identity,png,gt,pred,points,row,out):
    out=Path(out)
    if hashlib.sha256(png).hexdigest()!=identity.sha256:raise ValueError("Canonical hash mismatch")
    with Image.open(io.BytesIO(png)) as image:
        if image.size!=(identity.width,identity.height):raise ValueError("Canonical size mismatch")
        rgb=np.asarray(image.convert("RGB"))
    if pred.shape!=gt.shape or pred.shape!=(identity.height,identity.width):raise ValueError("Raster mismatch")
    before=inventory(gt,pred)
    evidence={"policy":POLICY,"radiusPx":RADIUS,"maxChangedPixelFraction":MAX_DELTA,
              "baseline":before,"baselineMapSha256":write_map(out/"baseline.png",gt,pred),
              "sourceSha256":identity.sha256}
    start=time.perf_counter()
    try:
        candidate,result=propose(rgb,pred,points,row.get("roi"))
    except Exception as exc:
        candidate=pred.copy();result={"status":"ERROR","reason":type(exc).__name__,"error":str(exc)}
    evidence.update(result)
    evidence["refinementMs"]=(time.perf_counter()-start)*1000
    after=inventory(gt,candidate)
    evidence.update(candidate=after,deltaIoU=after["iou"]-before["iou"],
        deltaBoundaryF1=after["boundaryF1"]-before["boundaryF1"],
        changedPixels=int(np.count_nonzero(pred!=candidate)),
        candidateMapSha256=write_map(out/"candidate.png",gt,candidate),
        candidatePromptConsistent=prompt_adherence(candidate,points)["allMatched"])
    return evidence
