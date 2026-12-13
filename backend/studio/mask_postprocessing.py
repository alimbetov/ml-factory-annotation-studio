"""Explicit non-destructive mask proposals. Never silently clean or approve."""
import numpy as np
from .mask_topology import topology
from .geometry import mask_from_array

OPERATIONS=("OPEN","CLOSE","ERODE","DILATE","REMOVE_SMALL","FILL_SMALL_HOLES")


def propose(mask,operation,value):
    import cv2
    a=np.asarray(mask)
    if a.ndim!=2 or a.size>12_000_000:
        raise ValueError("Post-processing limit: 12 megapixels")
    h,w=a.shape
    mask_from_array(a,w,h)
    a=np.ascontiguousarray(a,dtype=np.uint8)
    if operation not in OPERATIONS or type(value) is not int:
        raise ValueError("Invalid post-processing operation")
    if operation in OPERATIONS[:4]:
        if not 1<=value<=15:raise ValueError("Radius must be 1–15 px")
        kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*value+1,2*value+1))
        op={"OPEN":cv2.MORPH_OPEN,"CLOSE":cv2.MORPH_CLOSE,"ERODE":cv2.MORPH_ERODE,"DILATE":cv2.MORPH_DILATE}[operation]
        changed=cv2.morphologyEx(a,op,kernel,borderType=cv2.BORDER_CONSTANT,borderValue=0)
    else:
        if not 1<=value<=100_000:raise ValueError("Area threshold must be 1–100000 px")
        changed=a.copy()
        if operation=="REMOVE_SMALL":
            n,labels,stats,_=cv2.connectedComponentsWithStats(a,connectivity=8)
            remove=stats[:,cv2.CC_STAT_AREA]<=value
            remove[0]=False
            changed[remove[labels]]=0
        else:
            # Pad background so exterior can never be mistaken for a hole.
            bg=np.pad(1-a,1,constant_values=1)
            n,labels,stats,_=cv2.connectedComponentsWithStats(bg,connectivity=4)
            exterior=labels[0,0]
            fill=stats[:,cv2.CC_STAT_AREA]<=value
            fill[0]=False;fill[exterior]=False
            changed[fill[labels[1:-1,1:-1]]]=1
    mask_from_array(changed,w,h)  # empty output rejected, not a negative example
    before=topology(a);after=topology(changed)
    added=int(np.count_nonzero(changed & (1-a)))
    removed=int(np.count_nonzero(a & (1-changed)))
    iou=float(np.count_nonzero(a&changed)/np.count_nonzero(a|changed))
    return changed,{"operation":operation,"value":value,"before":before,"after":after,
                    "addedPixels":added,"removedPixels":removed,"iou":iou,
                    "areaDeltaFraction":(after["area"]-before["area"])/before["area"],
                    "reviewRequired":True}
