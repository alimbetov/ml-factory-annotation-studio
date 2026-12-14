"""Bounded CCW affine rotation and deterministic sibling augmentation plans.

Coordinates are pixel edges (pixel centers at x+.5,y+.5). The exact same
inverse affine maps image and label rasters. RLE is authoritative after
arbitrary rotation. No automatic approval, training admission or recursive
resampling. OpenCV is needed for topology admission, not image interpolation.
"""
import io
import math
import json
import numpy as np
from PIL import Image,__version__ as PIL_VERSION
from pycocotools import mask as cm
from .geometry import coco_stats,mask_from_array,validate_objects
from .images import digest

PROFILES={"ADVANCED":20,"LIGHT":90,"STANDARD":30,"EXPERT":10}
PHOTOMETRIC=("BRIGHTNESS","CONTRAST","GAMMA","SATURATION","GAUSSIAN_BLUR","GAUSSIAN_NOISE")
MAX_PIXELS=12_000_000
MAX_BATCH_PIXELS=120_000_000
MAX_MASK_WORK=240_000_000
MAX_VARIANTS=128
MAX_ENCODED_BYTES=256*1024**2
SMALL_COMPONENT_PIXELS=64
QUALITY_POLICY="NO_CLIP_SMALL_COMPONENT_V1"

class UnsafeRotation(ValueError):
    """Known geometry QC rejection; unexpected failures must not be skipped."""

def geometry(w,h,degrees):
    if type(degrees) is not int or not 0<=degrees<360:
        raise ValueError("Rotation must be an integer CCW angle 0–359")
    if type(w) is not int or type(h) is not int or min(w,h)<1 or w*h>MAX_PIXELS:
        raise ValueError("Affine rotation source limit: 12 megapixels")
    a=math.radians(degrees)
    c,s=math.cos(a),math.sin(a)
    if degrees%90==0:c,s={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}[degrees]
    nw=math.ceil(abs(c)*w+abs(s)*h);nh=math.ceil(abs(s)*w+abs(c)*h)
    if nw>8192 or nh>8192 or nw*nh>MAX_PIXELS:
        raise ValueError("Expanded affine canvas exceeds 12 megapixels or 8192 px")
    inverse=(c,-s,w/2-c*nw/2+s*nh/2,s,c,h/2-s*nw/2-c*nh/2)
    forward=(c,s,nw/2-c*w/2-s*h/2,-s,c,nh/2+s*w/2-c*h/2)
    return nw,nh,forward,inverse

def photo_sequence(steps):
    if not isinstance(steps,list) or len(steps)>6:
        raise ValueError("Expected up to six photometric steps")
    seen=set();out=[]
    for item in steps:
        if not isinstance(item,dict) or set(item)!={"operation","parameters"} or item["operation"] not in PHOTOMETRIC:
            raise ValueError("Unsupported composable operation")
        op=item["operation"];p=item["parameters"]
        if op in seen or not isinstance(p,dict):raise ValueError("Duplicate/invalid photometric step")
        seen.add(op)
        def numeric(v,lo,hi):return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi
        if op=="GAUSSIAN_NOISE":
            if set(p)!={"sigma","seed"} or not numeric(p["sigma"],0,30) or type(p["seed"]) is not int or not 0<=p["seed"]<2**32:
                raise ValueError("Invalid noise parameters")
        else:
            lo,hi=(0,10) if op=="GAUSSIAN_BLUR" else (.5,2)
            if set(p)!={"factor"} or not numeric(p["factor"],lo,hi):raise ValueError("Invalid photometric factor")
        out.append({"operation":op,"parameters":dict(p)})
    return out

def plan(w,h,object_count,profile,*,step=None,variants=None,fixed_canvas=False):
    if type(object_count) is not int or not 1<=object_count<=200:raise ValueError("Positive approved annotations required")
    if profile=="CUSTOM":
        if type(step) is not int or not 5<=step<=180 or 360%step:raise ValueError("Custom step must divide 360 (5–180 degrees)")
    else:
        if profile not in PROFILES or step is not None:raise ValueError("Invalid rotation profile")
        step=PROFILES[profile]
    variants=[] if variants is None else variants
    if not isinstance(variants,list) or len(variants)>6:raise ValueError("Maximum six photometric variants")
    variants=[photo_sequence(seq) for seq in variants]
    if any(not seq for seq in variants) or len({json.dumps(seq,sort_keys=True) for seq in variants})!=len(variants):
        raise ValueError("Empty or duplicate photometric variant")
    entries=[];pixels=0
    for angle in range(0,360,step):
        if fixed_canvas:
            if min(w,h)<1 or w*h>MAX_PIXELS or max(w,h)>8192:raise ValueError("SARA target limit")
            nw,nh=w,h
        else:nw,nh,_,_=geometry(w,h,angle)
        for seq in ([[]] if angle else [])+variants:
            entries.append({"degrees":angle,"photometric":seq})
            pixels+=nw*nh
    if not entries or len(entries)>MAX_VARIANTS or pixels>MAX_BATCH_PIXELS or pixels*object_count>MAX_MASK_WORK:
        raise ValueError("Rotation profile exceeds local budget; use fewer variants, a crop, or Training Factory")
    return {"profile":profile,"step":step,"orientations":360//step,"newImages":len(entries),
            "outputPixels":pixels,"maskWorkPixels":pixels*object_count,
            "estimatedBytes":pixels*5+len(entries)*65536,"entries":entries}

def require_full_canvas(w,h,nw,nh,forward):
    # Continuous pixel-edge domain: a rotated rectangle is convex, so all
    # four corners inside the output imply the complete source field fits.
    a,b,c,d,e,f=forward
    corners=[(a*x+b*y+c,d*x+e*y+f) for x,y in ((0,0),(w,0),(0,h),(w,h))]
    if any(not math.isfinite(v) for p in corners for v in p):
        raise UnsafeRotation("Rotation clipping risk: nonfinite canvas geometry")
    # Only roundoff at exact boundaries is tolerated, not a pixel of clipping.
    eps=1e-9
    if any(x< -eps or y< -eps or x>nw+eps or y>nh+eps for x,y in corners):
        raise UnsafeRotation("Rotation clipping risk: source field exceeds canvas")
    return corners

def _rotate(image,size,inverse,resample):
    return image.transform(size,Image.Transform.AFFINE,inverse,resample=resample,fillcolor=0)

def nearest_map(w,h,nw,nh,inverse):
    """Float64 floor-at-center sampling; row blocks bound scratch memory."""
    c,s=inverse[0],inverse[3]
    result=np.empty((nh,nw),np.int32)
    x=np.arange(nw,dtype=np.float64)[None,:]+.5-nw/2
    for start in range(0,nh,128):
        stop=min(start+128,nh)
        y=np.arange(start,stop,dtype=np.float64)[:,None]+.5-nh/2
        xx=np.floor(c*x-s*y+w/2).astype(np.int32)
        yy=np.floor(s*x+c*y+h/2).astype(np.int32)
        valid=(xx>=0)&(xx<w)&(yy>=0)&(yy<h)
        result[start:stop]=np.where(valid,yy*w+xx,w*h)
    return result

def project_nearest(source,mapping):
    return np.take(np.concatenate((source.ravel(),np.zeros(1,dtype=source.dtype))),mapping)

def _guard_small_regions(labels,stats,sampled,indices,kind):
    """Fail if any pixel of a small labeled region has no output sample."""
    small=np.zeros(len(stats),dtype=bool)
    for i in indices:
        small[i]=stats[i,4]<=SMALL_COMPONENT_PIXELS
    if not small.any():return 0
    selected=small[labels]
    if np.any(selected & ~sampled):
        raise UnsafeRotation("Rotation risks losing pixels of a small "+kind)
    return int(small.sum())

def _guard_holes(source,changed,mapping,sampled):
    import cv2
    # Explicitly identify exterior via padded background. Match each interior
    # hole independently: equal counts alone could hide loss and creation.
    def regions(mask):
        n,labels,stats,_=cv2.connectedComponentsWithStats(
            np.pad(1-mask,1,constant_values=1),connectivity=4)
        ext=int(labels[0,0])
        return n,np.ascontiguousarray(labels[1:-1,1:-1]),stats,ext
    n,labels,stats,ext=regions(source)
    out_n,out_labels,_,out_ext=regions(changed)
    holes=[i for i in range(1,n) if i!=ext]
    out_holes={i for i in range(1,out_n) if i!=out_ext}
    if len(holes)!=len(out_holes):raise UnsafeRotation("Rotation changed hole topology")
    if not holes:return 0,0
    small=_guard_small_regions(labels,stats,sampled,holes,"hole")
    projected=project_nearest(labels,mapping)
    is_hole=(projected!=0)&(projected!=ext)
    pairs=np.unique(projected[is_hole].astype(np.int64)*out_n+out_labels[is_hole])
    if (len(pairs)!=len(holes) or set((pairs//out_n).tolist())!=set(holes)
            or set((pairs%out_n).tolist())!=out_holes):
        raise UnsafeRotation("Rotation lost, merged or replaced an individual hole")
    counts=np.bincount(projected.ravel(),minlength=n)
    if any(not .7*stats[i,4]<=counts[i]<=1.3*stats[i,4] for i in holes):
        raise UnsafeRotation("Rotation changed individual hole area beyond 30%")
    return len(holes),small

def _component_guard(source,changed,mapping,sampled):
    try:import cv2
    except ImportError as exc:raise ValueError("Affine rotation requires the OpenCV CPU pack for topology QC") from exc
    n,labels,stats,_=cv2.connectedComponentsWithStats(source,connectivity=8)
    projected=project_nearest(labels,mapping)
    if not np.array_equal(projected>0,changed>0):raise ValueError("Label projection mismatch")
    counts=np.bincount(projected.ravel(),minlength=n)
    if np.any(counts[1:]==0):raise UnsafeRotation("Rotation lost a foreground component")
    old=stats[1:,cv2.CC_STAT_AREA]
    small=_guard_small_regions(labels,stats,sampled,range(1,n),"foreground component")
    if np.any(counts[1:]<.7*old) or np.any(counts[1:]>1.3*old):raise UnsafeRotation("Rotation changed component area beyond 30%")
    out_n,out_labels=cv2.connectedComponents(changed,connectivity=8)
    # Every original component maps to exactly one distinct output component.
    inside=projected>0
    pairs=np.unique(projected[inside].astype(np.int64)*out_n+out_labels[inside])
    if out_n!=n or len(pairs)!=n-1 or len(np.unique(pairs//out_n))!=n-1 or len(np.unique(pairs%out_n))!=n-1:
        raise UnsafeRotation("Rotation merged or split foreground components")
    before_holes,small_holes=_guard_holes(source,changed,mapping,sampled)
    return {"sourceArea":int(source.sum()),"outputArea":int(changed.sum()),"components":n-1,
            "holes":before_holes,"protectedSmallComponents":small,"protectedSmallHoles":small_holes}

def apply_rotation(png,objects,params,categories=None):
    if not isinstance(params,dict) or set(params)!={"degrees","photometric"}:raise ValueError("Expected degrees and photometric sequence")
    sequence=photo_sequence(params["photometric"])
    angle=params["degrees"]
    if angle==0 and not sequence:raise ValueError("Identity rotation is not a new sample")
    with Image.open(io.BytesIO(png)) as original:
        if original.format!="PNG" or original.mode not in ("RGB","RGBA"):raise ValueError("Expected canonical RGB/RGBA PNG")
        w,h=original.size
        nw,nh,forward,inverse=geometry(w,h,angle)
        corners=require_full_canvas(w,h,nw,nh,forward)
        objects=validate_objects(objects,w,h,categories)
        if not objects or nw*nh*len(objects)>MAX_MASK_WORK:raise ValueError("Rotation mask work limit or empty annotation")
        # Validate label geometry before rendering the image.
        mapping=nearest_map(w,h,nw,nh,inverse)
        sampled=np.zeros(w*h+1,dtype=bool)
        sampled[mapping.ravel()]=True
        sampled=sampled[:w*h].reshape(h,w)
        result=[];changes=[]
        for obj in objects:
            source=np.ascontiguousarray(cm.decode(coco_stats(obj,w,h)["rle"]),dtype=np.uint8)
            changed=project_nearest(source,mapping)
            if not changed.any():raise UnsafeRotation("Rotation lost an annotated instance")
            report=_component_guard(source,changed,mapping,sampled)
            result.append({"id":obj["id"],"categoryId":obj["categoryId"],"geometryType":"MASK","maskRle":mask_from_array(changed,nw,nh)})
            changes.append({"instanceId":obj["id"],**report})
        if angle%90==0:
            image=original.copy() if angle==0 else original.transpose({90:Image.Transpose.ROTATE_90,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_270}[angle])
        else:image=_rotate(original,(nw,nh),inverse,Image.Resampling.BICUBIC)
    output=io.BytesIO();image.save(output,format="PNG");data=output.getvalue()
    steps=[]
    from .augmentation import apply
    for step in sequence:
        data,after,aw,ah,recipe=apply(data,result,step["operation"],step["parameters"],categories)
        if after!=result or (aw,ah)!=(nw,nh):raise ValueError("Photometric transform changed geometry")
        steps.append(recipe)
    import cv2
    return data,validate_objects(result,nw,nh,categories),nw,nh,{"version":1,"operation":"ROTATE_AFFINE",
        "parameters":{"degrees":angle,"photometric":sequence},"inputSha256":digest(png),"outputSha256":digest(data),
        "inputSize":[w,h],"outputSize":[nw,nh],"coordinateConvention":"PIXEL_EDGES_CCW",
        "forwardAffine":list(forward),"inverseAffine":list(inverse),"canvas":"EXPAND","fill":0,
        "imageInterpolation":"EXACT" if angle%90==0 else "BICUBIC","maskInterpolation":"NEAREST_FLOAT64_PIXEL_CENTER_FLOOR",
        "qualityGate":{"policy":QUALITY_POLICY,"status":"PASS","sourceCorners":corners,
                       "smallRegionMaxPixels":SMALL_COMPONENT_PIXELS,"componentAreaRatio":[.7,1.3]},
        "geometryChanges":changes,"photometricSteps":steps,"engine":"Pillow "+PIL_VERSION+" / NumPy "+np.__version__+" / OpenCV "+cv2.__version__}


def preview_thumbnails(data,objects,w,h):
    """Small, read-only RGB and mask overlay of actual rendered pixels."""
    with Image.open(io.BytesIO(data)) as im:
        thumb=im.convert("RGB")
        thumb.thumbnail((480,400),Image.Resampling.LANCZOS)
    overlay=thumb.copy()
    palette=((255,110,40),(30,220,160),(110,170,255),(240,100,225),(230,230,70),(80,210,235))
    colors={key:palette[i%len(palette)] for i,key in enumerate(sorted({o["categoryId"] for o in objects}))}
    for obj in objects:
        m=cm.decode(coco_stats(obj,w,h)["rle"])
        alpha=Image.fromarray(m*110).resize(thumb.size,Image.Resampling.NEAREST)
        overlay.paste(colors[obj["categoryId"]],(0,0,*thumb.size),alpha)
    def encode(im):
        out=io.BytesIO();im.save(out,format="PNG");return out.getvalue()
    return encode(thumb),encode(overlay)
