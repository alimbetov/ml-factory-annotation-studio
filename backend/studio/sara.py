"""SARA V1: fixed 1:1 ROI from verified original canonical source."""
import io,math
import numpy as np
from PIL import Image,__version__ as PIL_VERSION
from pycocotools import mask as cm
from .images import digest,import_image
from .geometry import validate_objects,coco_stats,mask_from_array
from .preparation import Recipe,render
from .source_preparation import collect,same_json
from .rotation_augmentation import (UnsafeRotation,MAX_PIXELS,MAX_MASK_WORK,
    photo_sequence,nearest_map,project_nearest,_component_guard,QUALITY_POLICY)

POLICY="SARA_FIXED_CENTER_1_TO_1_V1"

def context(db,asset):
    if asset["kind"]!="CANONICAL_IMAGE" or asset["operation"]!="PREPARE":
        raise ValueError("SARA_REQUIRES_PREPARED_ROI: выберите вырезку 1:1 из оригинала до аннотирования")
    root,provenance=collect(db,asset)
    if not provenance or len(provenance["chain"])!=1:
        raise ValueError("SARA requires one direct preparation edge")
    # Independently tie the canonical root to original source bytes.
    if root["source_format"]=="VIDEO_FRAME":
        from .export import video_lineage
        video_lineage(db,root,root["project_id"],set())
        frame=db.execute("SELECT frame_blob FROM video_frames WHERE asset_id=?",(root["id"],)).fetchone()
        if frame is None or import_image(frame[0])["canonical"]!=root["canonical_blob"]:
            raise ValueError("SARA_FRAME_CANONICAL_MISMATCH")
    elif import_image(root["source_blob"])["canonical"]!=root["canonical_blob"]:
        raise ValueError("SARA_SOURCE_CANONICAL_MISMATCH")
    meta=provenance["chain"][0]["metadata"]
    p=Recipe(**meta["recipe"]);p.validate()
    if (p.crop is None or p.rotation!=0 or p.output is not None and tuple(p.output)!=tuple(p.crop[2:])
            or (p.brightness,p.contrast,p.gamma)!=(1,1,1)):
        raise ValueError("SARA requires a direct 1:1 crop, without rotation, resize or enhancement")
    x,y,w,h=p.crop
    if (w,h)!=(asset["width"],asset["height"]) or w*h>MAX_PIXELS or max(w,h)>8192:
        raise ValueError("SARA target dimensions mismatch or limit")
    actual,size,actual_meta=render(root["canonical_blob"],p)
    if size!=(w,h) or actual!=asset["canonical_blob"] or not same_json(meta,actual_meta):
        raise ValueError("SARA base ROI replay mismatch")
    return {"policy":POLICY,"sourceAssetId":root["id"],"sourceCanonicalSha256":root["canonical_sha"],
            "sourceSha256":root["source_sha"],"sourceSize":[root["width"],root["height"]],
            "baseAssetId":asset["id"],"baseCanonicalSha256":asset["canonical_sha"],
            "roi":[x,y,w,h],"targetSize":[w,h],"scale":1,"center":[x+w/2,y+h/2]},root["canonical_blob"]

def matrices(ctx,angle):
    if type(angle) is not int or not 0<=angle<360:raise ValueError("Invalid SARA angle")
    x,y,w,h=ctx["roi"];theta=math.radians(angle)
    c,s=math.cos(theta),math.sin(theta)
    if angle%90==0:c,s={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}[angle]
    inv=(c,-s,w/2-c*w/2+s*h/2,s,c,h/2-s*w/2-c*h/2)
    forward=(c,s,w/2-c*w/2-s*h/2,-s,c,h/2+s*w/2-c*h/2)
    source_inverse=(inv[0],inv[1],inv[2]+x,inv[3],inv[4],inv[5]+y)
    corners=[[source_inverse[0]*u+source_inverse[1]*v+source_inverse[2],
              source_inverse[3]*u+source_inverse[4]*v+source_inverse[5]] for u,v in ((0,0),(w,0),(0,h),(w,h))]
    sw,sh=ctx["sourceSize"];eps=1e-9
    if any(not -eps<=a<=sw+eps or not -eps<=b<=sh+eps for a,b in corners):
        raise UnsafeRotation("SARA_SOURCE_OUT_OF_BOUNDS: окно выходит за границы оригинала")
    exact=angle%90==0 and all(abs(source_inverse[i]-round(source_inverse[i]))<eps for i in (2,5))
    margin=0 if exact else 2
    if any(a<margin-eps or b<margin-eps or a>sw-margin+eps or b>sh-margin+eps for a,b in corners):
        raise UnsafeRotation("SARA_SOURCE_INTERPOLATION_MARGIN: недостаточно исходных пикселей")
    return forward,inv,source_inverse,corners,exact

def require_object_inside(mask,forward,w,h):
    a,b,c,d,e,f=forward;rx=(abs(a)+abs(b))/2;ry=(abs(d)+abs(e))/2
    for start in range(0,h,128):
        yy,xx=np.nonzero(mask[start:start+128])
        if not len(xx):continue
        xx=xx.astype(np.float64)+.5;yy=yy.astype(np.float64)+start+.5
        tx=a*xx+b*yy+c;ty=d*xx+e*yy+f
        if tx.min()-rx< -1e-9 or ty.min()-ry< -1e-9 or tx.max()+rx>w+1e-9 or ty.max()+ry>h+1e-9:
            raise UnsafeRotation("SARA_OBJECT_CLIPPING: размеченный объект выходит за границы результата")

def apply_roi(ctx,source_png,base_png,objects,params,categories=None):
    if not isinstance(params,dict) or set(params)!={"degrees","photometric"}:raise ValueError("Invalid SARA parameters")
    angle=params["degrees"];sequence=photo_sequence(params["photometric"])
    if angle==0 and not sequence:raise ValueError("Identity rotation is not a new sample")
    if digest(source_png)!=ctx["sourceCanonicalSha256"] or digest(base_png)!=ctx["baseCanonicalSha256"]:
        raise ValueError("SARA source/base checksum mismatch")
    x,y,w,h=ctx["roi"]
    forward,inv,source_inverse,corners,exact=matrices(ctx,angle)
    objects=validate_objects(objects,w,h,categories)
    if not objects or w*h*len(objects)>MAX_MASK_WORK:raise ValueError("SARA mask work limit")
    mapping=nearest_map(w,h,w,h,inv)
    sampled=np.zeros(w*h+1,dtype=bool);sampled[mapping.ravel()]=True;sampled=sampled[:w*h].reshape(h,w)
    result=[];changes=[]
    for obj in objects:
        mask=np.ascontiguousarray(cm.decode(coco_stats(obj,w,h)["rle"]),dtype=np.uint8)
        # An object intersecting the base crop edge may already be truncated.
        # New source context cannot establish the missing portion from this ROI.
        if angle%360 and (mask[0,:].any() or mask[-1,:].any() or mask[:,0].any() or mask[:,-1].any()):
            raise UnsafeRotation("SARA_BASE_EDGE_OBJECT: полнота объекта на границе базовой ROI не доказана")
        require_object_inside(mask,forward,w,h)
        points=[]
        for u,v in obj.get("points",[]):
            tx=forward[0]*u+forward[1]*v+forward[2];ty=forward[3]*u+forward[4]*v+forward[5]
            if not -1e-9<=tx<=w+1e-9 or not -1e-9<=ty<=h+1e-9:
                raise UnsafeRotation("SARA_POLYGON_CLIPPING: контур выходит за границы результата")
            points.append([min(w,max(0,tx)),min(h,max(0,ty))])
        changed=project_nearest(mask,mapping)
        if not changed.any():raise UnsafeRotation("SARA_OBJECT_LOST")
        report=_component_guard(mask,changed,mapping,sampled)
        item={"id":obj["id"],"categoryId":obj["categoryId"]}
        if points:
            item["points"]=points
            if not np.array_equal(cm.decode(coco_stats(item,w,h)["rle"]),changed):
                item["maskRle"]=mask_from_array(changed,w,h)
        else:item.update(geometryType="MASK",maskRle=mask_from_array(changed,w,h))
        result.append(item);changes.append({"instanceId":obj["id"],**report})
    result=validate_objects(result,w,h,categories)
    with Image.open(io.BytesIO(source_png)) as original:
        if original.format!="PNG" or original.size!=tuple(ctx["sourceSize"]) or original.mode not in ("RGB","RGBA"):
            raise ValueError("SARA invalid original")
        image=original.transform((w,h),Image.Transform.AFFINE,source_inverse,
              resample=Image.Resampling.NEAREST if exact else Image.Resampling.BICUBIC)
    out=io.BytesIO();image.save(out,format="PNG");data=out.getvalue()
    steps=[]
    from .augmentation import apply
    for step in sequence:
        data,after,aw,ah,recipe=apply(data,result,step["operation"],step["parameters"],categories)
        if after!=result or (aw,ah)!=(w,h):raise ValueError("SARA photometric geometry mismatch")
        steps.append(recipe)
    import cv2
    return data,result,w,h,{"version":1,"operation":"ROTATE_AFFINE",
        "parameters":{"degrees":angle,"photometric":sequence},"inputSha256":digest(base_png),"outputSha256":digest(data),
        "inputSize":[w,h],"outputSize":[w,h],"canvas":"SOURCE_ROI_FIXED","sourceAware":ctx,
        "annotationCoordinateSpace":"OUTPUT_PIXEL_EDGES",
        "forwardAffine":list(forward),"inverseAffine":list(inv),"sourceInverseAffine":list(source_inverse),
        "sourceWindowCorners":corners,"imageInterpolation":"EXACT_GRID" if exact else "BICUBIC",
        "maskInterpolation":"NEAREST_FLOAT64_PIXEL_CENTER_FLOOR","coverageReviewRequired":True,
        "qualityGate":{"policy":QUALITY_POLICY,"status":"PASS","sourceBounds":"PASS","objectBounds":"PASS"},
        "geometryChanges":changes,"photometricSteps":steps,
        "engine":"Pillow "+PIL_VERSION+" / NumPy "+np.__version__+" / OpenCV "+cv2.__version__}

def renderer(db,asset):
    ctx,source=context(db,asset)
    from .project_augmentation_policy import pinned, check_candidate
    bound,policy=pinned(db,asset["id"])
    def run(base,objects,operation,params,labels):
        if operation!="ROTATE_AFFINE":raise ValueError("Invalid SARA operation")
        check_candidate(bound,policy,asset["width"],asset["height"],params)
        return apply_roi(ctx,source,base,objects,params,labels)
    return run
