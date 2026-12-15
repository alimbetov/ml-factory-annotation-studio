"""Bounded image dimension diagnostics and non-publishing tile plans."""
from dataclasses import dataclass
import math

PROFILES={"256":(256,256),"384":(384,384),"512":(512,512),"640":(640,640),"768":(768,768),"1024":(1024,1024),"2048":(2048,2048)}
PROFILE_VERSION=1


def projected_size(width,height,target_width,target_height,minimum_px=8):
    """Actual content dimensions, not padded canvas dimensions; advisory only."""
    if any(type(v) is not int or v<=0 for v in (width,height,target_width,target_height,minimum_px)):
        raise ValueError("Invalid dimensions")
    sx,sy=target_width/width,target_height/height
    return {"scaleX":sx,"scaleY":sy,"areaScale":sx*sy,
            "sourceMinWidthForTarget":math.ceil(minimum_px/sx),
            "sourceMinHeightForTarget":math.ceil(minimum_px/sy)}


@dataclass(frozen=True)
class Tile:
    x:int
    y:int
    width:int
    height:int

    @property
    def crop(self):
        return (self.x,self.y,self.width,self.height)


def plan_tiles(width,height,size,overlap,*,max_tiles=256):
    """Deterministic full coverage with right/bottom edge anchored windows.
    No resampling or padding; small images produce smaller windows.
    """
    if any(type(v) is not int for v in (width,height,size,overlap,max_tiles)):
        raise ValueError("Expected integer tile parameters")
    if not (0<width*height<=60_000_000 and width>0 and height>0 and size in (512,640,1024)
            and 0<=overlap<size and 1<=max_tiles<=256):
        raise ValueError("Invalid tiling bounds")
    step=size-overlap
    def count(n):
        return 1 if n<=size else 1+math.ceil((n-size)/step)
    if count(width)*count(height)>max_tiles:
        raise ValueError("Tile count exceeds limit")
    def axis(n):
        if n<=size:return [0]
        return list(range(0,n-size,step))+[n-size]
    return tuple(Tile(x,y,min(size,width),min(size,height)) for y in axis(height) for x in axis(width))
