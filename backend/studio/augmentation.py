"""Parameterized additional AUG operations; raster geometry is authoritative."""
import io
import math
import numpy as np
from PIL import Image,ImageEnhance,ImageFilter,__version__ as PIL_VERSION
from pycocotools import mask as cm
from .geometry import coco_stats,mask_from_array,validate_objects
from .images import MAX_PIXELS,digest

EXTRA_OPERATIONS=("RESIZE","CROP","BRIGHTNESS","CONTRAST","GAMMA","SATURATION","GAUSSIAN_BLUR","GAUSSIAN_NOISE","ROTATE_AFFINE")

def number(value,lo,hi):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError("Invalid augmentation parameter")
    return float(value)

def integer(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:
        raise ValueError("Invalid integer parameter")
    return value

def apply(png,objects,operation,params,categories=None):
    if operation not in EXTRA_OPERATIONS or not isinstance(params,dict): raise ValueError("Unknown operation")
    if operation=="ROTATE_AFFINE":
        from .rotation_augmentation import apply_rotation
        return apply_rotation(png,objects,params,categories)
    with Image.open(io.BytesIO(png)) as source:
        if source.format!="PNG" or source.width*source.height>MAX_PIXELS: raise ValueError("Invalid canonical image")
        image=source.copy()
    w,h=image.size
    objects=validate_objects(objects,w,h,categories)
    changes=[]
    if operation in ("RESIZE","CROP"):
        if operation=="RESIZE":
            if set(params)!={"width","height"}: raise ValueError("Expected width and height")
            nw,nh=integer(params["width"],1,8192),integer(params["height"],1,8192)
            if nw*nh>MAX_PIXELS: raise ValueError("Output pixel limit")
            image=image.resize((nw,nh),Image.Resampling.LANCZOS)
        else:
            if set(params)!={"x","y","width","height","minVisibleFraction"}: raise ValueError("Expected crop and visibility threshold")
            x,y=integer(params["x"],0,w-1),integer(params["y"],0,h-1)
            nw,nh=integer(params["width"],1,w-x),integer(params["height"],1,h-y)
            threshold=number(params["minVisibleFraction"],0,1)
            image=image.crop((x,y,x+nw,y+nh))
        transformed=[]
        for obj in objects:
            mask=cm.decode(coco_stats(obj,w,h)["rle"])
            if operation=="RESIZE":
                changed=np.array(Image.fromarray(mask).resize((nw,nh),Image.Resampling.NEAREST))
                # Conservative lossless round-trip gate (stronger than only component counts).
                inverse=np.array(Image.fromarray(changed).resize((w,h),Image.Resampling.NEAREST))
                if not np.array_equal(mask,inverse):
                    raise ValueError("Resize would lose raster geometry; choose another size")
            else:
                changed=mask[y:y+nh,x:x+nw]
                fraction=float(changed.sum()/mask.sum())
                changes.append({"instanceId":obj["id"],"visibleFraction":fraction})
                if fraction==0:
                    changes[-1]["result"]="EXCLUDED_INVISIBLE"
                    continue
                if fraction<threshold: raise ValueError("Visible instance below crop threshold")
            obj2={"id":obj["id"],"categoryId":obj["categoryId"],"geometryType":"MASK",
                  "maskRle":mask_from_array(changed,nw,nh)}
            if operation=="CROP": changes[-1]["result"]="RETAINED"
            if operation=="RESIZE": changes.append({"instanceId":obj["id"],"result":"RETAINED"})
            # Collect only validated transformed objects.
            transformed.append(obj2)
        objects=transformed
        if not objects: raise ValueError("Empty crop requires independent negative review")
    else:
        alpha=image.getchannel("A") if image.mode=="RGBA" else None
        rgb=image.convert("RGB")
        if operation=="GAUSSIAN_NOISE":
            if set(params)!={"sigma","seed"}: raise ValueError("Expected sigma and seed")
            sigma=number(params["sigma"],0,30)
            seed=integer(params["seed"],0,2**32-1)
            rng=np.random.default_rng(seed)
            values=np.array(rgb,dtype=np.float32)
            noise=rng.normal(0,sigma,values.shape)
            rgb=Image.fromarray(np.clip(np.rint(values+noise),0,255).astype(np.uint8))
        else:
            if set(params)!={"factor"}: raise ValueError("Expected factor")
            factor=number(params["factor"],0,10) if operation=="GAUSSIAN_BLUR" else number(params["factor"],.5,2)
            if operation=="GAMMA": rgb=rgb.point([round(255*(i/255)**(1/factor)) for i in range(256)]*3)
            elif operation=="GAUSSIAN_BLUR": rgb=rgb.filter(ImageFilter.GaussianBlur(factor))
            else: rgb={"BRIGHTNESS":ImageEnhance.Brightness,"CONTRAST":ImageEnhance.Contrast,
                       "SATURATION":ImageEnhance.Color}[operation](rgb).enhance(factor)
        if alpha is not None: rgb.putalpha(alpha)
        image=rgb
    out=io.BytesIO()
    image.save(out,format="PNG")
    data=out.getvalue()
    nw,nh=image.size
    recipe={"version":1,"operation":operation,
        "parameters":params,"inputSha256":digest(png),"outputSha256":digest(data),"inputSize":[w,h],
        "outputSize":[nw,nh],"geometryChanges":changes,"engine":"Pillow "+PIL_VERSION+" / NumPy "+np.__version__}
    if operation not in ("RESIZE","CROP"):
        from .material_visibility import inspect_visibility
        recipe["visibilityReport"]=inspect_visibility(png,data,objects,nw,nh)
    return data,validate_objects(objects,nw,nh,categories),nw,nh,recipe
