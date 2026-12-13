"""Model-neutral request and immutable proposal. No Qt or torch dependencies."""
from __future__ import annotations

from dataclasses import dataclass
import math
import uuid
import numpy as np

from .geometry import CATEGORIES, mask_from_array


@dataclass(frozen=True)
class ImageIdentity:
    asset_id: str
    sha256: str
    revision: int
    width: int
    height: int


@dataclass(frozen=True)
class Prompts:
    points: tuple[tuple[float, float, int], ...] = ()
    box: tuple[float, float, float, float] | None = None

    def arrays(self, image: ImageIdentity):
        if len(self.points) > 256 or (not self.points and self.box is None):
            raise ValueError("Expected point or box prompts")
        for x, y, label in self.points:
            if not (math.isfinite(x) and math.isfinite(y) and 0 <= x < image.width
                    and 0 <= y < image.height and label in (0, 1)):
                raise ValueError("Invalid point prompt")
        if self.box is not None:
            x0,y0,x1,y1 = self.box
            if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height):
                raise ValueError("Invalid box prompt")
        return (np.array([(x,y) for x,y,_ in self.points], dtype=np.float32) if self.points else None,
                np.array([label for _,_,label in self.points], dtype=np.int32) if self.points else None,
                np.array(self.box, dtype=np.float32) if self.box is not None else None)


@dataclass(frozen=True)
class Proposal:
    image: ImageIdentity
    proposal_id: str
    category: str
    counts: str
    model: str
    model_sha256: str
    score: float

    @classmethod
    def from_mask(cls, image, category, mask, model, model_sha256, score):
        if not isinstance(category,str) or not category or len(category)>128 or not math.isfinite(float(score)):
            raise ValueError("Invalid proposal category or score")
        rle = mask_from_array(mask, image.width, image.height)
        return cls(image, str(uuid.uuid4()), category, rle["counts"], model, model_sha256, float(score))

    def object(self):
        return {"id": self.proposal_id, "categoryId": self.category, "geometryType": "MASK",
                "maskRle": {"size": [self.image.height,self.image.width], "counts": self.counts}}


class NoConsistentCandidate(ValueError):
    """No nonempty prediction satisfying the original point prompts."""


def point_matches(mask,identity,prompts):
    prompts.arrays(identity)
    if mask.shape!=(identity.height,identity.width):
        raise ValueError("Mask shape mismatch")
    return [int(mask[int(y),int(x)])==label for x,y,label in prompts.points]


def consistent_mask(mask,identity,prompts):
    return bool(mask.any() and all(point_matches(mask,identity,prompts)))


def require_consistent_proposal(proposal,prompts):
    from pycocotools import mask as cm
    from .geometry import coco_stats
    image=proposal.image
    mask=cm.decode(coco_stats(proposal.object(),image.width,image.height)["rle"])
    if not consistent_mask(mask,image,prompts):
        raise NoConsistentCandidate("No nonempty candidate consistent with point prompts")
