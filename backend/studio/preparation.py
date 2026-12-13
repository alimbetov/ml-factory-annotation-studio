"""Versioned, deterministic preparation of an unannotated canonical image."""
from __future__ import annotations
from dataclasses import dataclass, asdict
import io
import math
from PIL import Image, ImageEnhance, ImageOps, __version__ as PIL_VERSION
from .images import MAX_PIXELS, digest

@dataclass(frozen=True)
class Recipe:
    rotation: int = 0
    crop: tuple[int,int,int,int] | None = None  # x,y,w,h after rotation
    brightness: float = 1.0
    contrast: float = 1.0
    gamma: float = 1.0
    output: tuple[int,int] | None = None
    fit: str = "CONTAIN"  # CONTAIN: no padding, LETTERBOX: exact size
    version: int = 1

    def validate(self):
        if self.version != 1 or type(self.rotation) is not int or not 0 <= self.rotation < 360:
            raise ValueError("Invalid recipe version or rotation")
        for value in (self.brightness,self.contrast,self.gamma):
            if type(value) not in (int,float) or not math.isfinite(value) or not .5 <= value <= 2:
                raise ValueError("Enhancement factors must be 0.5–2")
        if self.fit not in {"CONTAIN","LETTERBOX"}:
            raise ValueError("Unknown fit")
        if self.crop is not None:
            if len(self.crop)!=4 or any(type(v) is not int for v in self.crop) or min(self.crop[:2])<0 or min(self.crop[2:])<1:
                raise ValueError("Invalid crop")
        if self.output is not None:
            if len(self.output)!=2 or any(type(v) is not int or not 1 <= v <= 8192 for v in self.output) or math.prod(self.output)>MAX_PIXELS:
                raise ValueError("Invalid output dimensions")

def render(png: bytes, recipe: Recipe):
    recipe.validate()
    steps=[]
    with Image.open(io.BytesIO(png)) as original:
        if original.format!="PNG" or original.width*original.height>MAX_PIXELS:
            raise ValueError("Expected canonical PNG")
        image=original.copy()
    def record(name,before,**params):
        steps.append({"operation":name,"inputSize":list(before),"outputSize":list(image.size),**params})
    if recipe.rotation:
        before=image.size
        # Bound the expanded rectangle before allocating it.
        a=math.radians(recipe.rotation)
        if (math.ceil(abs(math.cos(a))*image.width+abs(math.sin(a))*image.height)+2)*(math.ceil(abs(math.sin(a))*image.width+abs(math.cos(a))*image.height)+2)>MAX_PIXELS:
            raise ValueError("Expanded image exceeds pixel limit")
        if recipe.rotation in (90,180,270):
            image=image.transpose({90:Image.Transpose.ROTATE_90,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_270}[recipe.rotation])
        else:
            image=image.rotate(recipe.rotation,resample=Image.Resampling.BICUBIC,expand=True,fillcolor=0)
        record("ROTATE_CCW",before,degrees=recipe.rotation,interpolation="EXACT" if recipe.rotation in (90,180,270) else "BICUBIC",fill=0)
    if recipe.crop is not None:
        x,y,w,h=recipe.crop
        if x+w>image.width or y+h>image.height:
            raise ValueError("Crop exceeds rotated image")
        before=image.size
        image=image.crop((x,y,x+w,y+h))
        record("CROP",before,xywh=[x,y,w,h])
    if (recipe.brightness,recipe.contrast,recipe.gamma)!=(1,1,1):
        before=image.size
        alpha=image.getchannel("A") if image.mode=="RGBA" else None
        rgb=image.convert("RGB")
        if recipe.brightness!=1:
            rgb=ImageEnhance.Brightness(rgb).enhance(recipe.brightness)
        if recipe.contrast!=1:
            rgb=ImageEnhance.Contrast(rgb).enhance(recipe.contrast)
        if recipe.gamma!=1:
            lut=[round(255*(i/255)**(1/recipe.gamma)) for i in range(256)]
            rgb=rgb.point(lut*3)
        if alpha is not None:
            rgb.putalpha(alpha)
        image=rgb
        record("ENHANCE",before,brightness=recipe.brightness,contrast=recipe.contrast,gamma=recipe.gamma)
    if recipe.output is not None:
        before=image.size
        image=ImageOps.contain(image,recipe.output,Image.Resampling.LANCZOS)
        record("RESIZE_CONTAIN",before,interpolation="LANCZOS")
        if recipe.fit=="LETTERBOX":
            before=image.size
            offset=((recipe.output[0]-image.width)//2,(recipe.output[1]-image.height)//2)
            canvas=Image.new(image.mode,recipe.output,0)
            canvas.paste(image,offset)
            image=canvas
            record("PAD",before,offset=list(offset),fill=0)
    output=io.BytesIO()
    image.save(output,format="PNG")
    data=output.getvalue()
    metadata={"recipe":asdict(recipe),"engine":"Pillow "+PIL_VERSION,"inputSha256":digest(png),
              "outputSha256":digest(data),"steps":steps}
    return data,image.size,metadata
