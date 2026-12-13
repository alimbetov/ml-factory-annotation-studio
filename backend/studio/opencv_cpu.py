"""Optional local classical segmentation. No Qt dependency or network access."""
from __future__ import annotations
import hashlib
import io
import time
import math
import numpy as np
from PIL import Image
from .images import digest
from .segmentation import Proposal,consistent_mask,NoConsistentCandidate
from .geometry import mask_from_array

class GrabCutCpu:
    """Serialized worker, canonical pixels. Box required unless both seed types exist."""
    def __init__(self):
        import cv2
        self.cv = cv2
        self.image = None
        self.rgb = None
        self.algorithm_sha = hashlib.sha256(
            ("grabcut-v1:opencv:" + cv2.__version__).encode()).hexdigest()

    def set_image(self, identity, png):
        if digest(png) != identity.sha256:
            raise ValueError("Canonical image SHA-256 mismatch")
        if self.image == identity:
            return 0.0
        self.image = self.rgb = None
        start = time.perf_counter()
        if not 0 < identity.width * identity.height <= 60_000_000:
            raise ValueError("Image size limit")
        with Image.open(io.BytesIO(png)) as source:
            if source.size != (identity.width, identity.height):
                raise ValueError("Image dimensions mismatch")
            self.rgb = np.array(source.convert("RGB"))
        self.image = identity
        return (time.perf_counter() - start) * 1000

    def predict(self, identity, category, prompts, refine=None):
        if self.image != identity:
            raise ValueError("Stale or unset image")
        if refine is not None:
            raise ValueError("GrabCut refinement ID not supported; resubmit all prompts")
        coords, labels, box = prompts.arrays(identity)
        cv = self.cv
        w, h = identity.width, identity.height
        if min(w,h) < 3:
            raise ValueError("Image too small for GrabCut")
        if box is None:
            if labels is None or set(labels.tolist()) != {0,1}:
                raise ValueError("GrabCut needs a box or both foreground and background seeds")
            mask = np.full((h,w), cv.GC_PR_BGD, dtype=np.uint8)
            # Probable foreground around explicit foreground clicks, no hard seeds invented.
            radius = max(2, min(w,h)//20)
            for (x,y), label in zip(coords,labels):
                if label == 1:
                    cv.circle(mask, (int(x),int(y)), radius, cv.GC_PR_FGD, -1)
        else:
            x0,y0,x1,y1 = box.tolist()
            l,t,r,b = math.floor(x0),math.floor(y0),math.ceil(x1),math.ceil(y1)
            if (l,t,r,b) == (0,0,w,h):
                raise ValueError("GrabCut box must leave background outside")
            mask = np.full((h,w), cv.GC_BGD, dtype=np.uint8)
            mask[t:b,l:r] = cv.GC_PR_FGD
        if coords is not None:
            seen = {}
            for (x,y),label in zip(coords,labels):
                p=(int(x),int(y))
                if p in seen and seen[p] != label:
                    raise ValueError("Conflicting seed labels")
                seen[p]=label
                mask[p[1],p[0]] = cv.GC_FGD if label else cv.GC_BGD
        if (np.count_nonzero((mask == cv.GC_FGD) | (mask == cv.GC_PR_FGD)) < 5
            or np.count_nonzero((mask == cv.GC_BGD) | (mask == cv.GC_PR_BGD)) < 5):
            raise ValueError("Insufficient foreground or background samples")
        bg = np.zeros((1,65),np.float64)
        fg = np.zeros((1,65),np.float64)
        cv.grabCut(self.rgb, mask, None, bg, fg, 5, cv.GC_INIT_WITH_MASK)
        binary = ((mask == cv.GC_FGD) | (mask == cv.GC_PR_FGD)).astype(np.uint8)
        if not consistent_mask(binary,identity,prompts):
            raise NoConsistentCandidate("No nonempty candidate consistent with point prompts")
        # Classical algorithm provides no calibrated confidence. Score 0 is a legacy placeholder.
        return Proposal.from_mask(identity,category,binary,"grabcut",self.algorithm_sha,0.0)

def refine_mask(mask, width, height, operation, radius=1):
    """Explicit, nonmutating morphology. Reject empty results; caller reviews topology."""
    import cv2
    mask_from_array(mask,width,height)
    if type(radius) is not int or not 1 <= radius <= 25:
        raise ValueError("Invalid morphology radius")
    operations={"open":cv2.MORPH_OPEN,"close":cv2.MORPH_CLOSE,
                "erode":cv2.MORPH_ERODE,"dilate":cv2.MORPH_DILATE}
    if operation not in operations:
        raise ValueError("Unknown refinement")
    kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*radius+1,2*radius+1))
    output=cv2.morphologyEx(np.asarray(mask,dtype=np.uint8),operations[operation],kernel,
                            borderType=cv2.BORDER_CONSTANT,borderValue=0)
    mask_from_array(output,width,height)
    return output
