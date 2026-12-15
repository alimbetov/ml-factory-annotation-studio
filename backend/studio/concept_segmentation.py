"""Model-neutral image concept request and bounded multi-instance proposals.

These are suggestions only, not a taxonomy classifier or negative declaration.
All geometry is in canonical pixel coordinates. No dependency on Qt or torch.
"""
from dataclasses import dataclass
import math
import re
import unicodedata

import numpy as np

from .segmentation import ImageIdentity,Proposal,Prompts
from .geometry import coco_stats

MAX_PIXELS=2_000_000
MAX_INSTANCES=32
SAM3_MODEL="sam3-concept"
SAM3_CODE_REVISION="e5c4f025d249bee7882e25251e6c331f3830d101"

@dataclass(frozen=True)
class ConceptPrompt:
    text: str | None = None
    example_box: tuple[float,float,float,float] | None = None
    threshold: float = .5

    def validate(self,image):
        if not (0<image.width*image.height<=MAX_PIXELS and image.width>=16 and image.height>=16):
            raise ValueError("Concept search supports 16px minimum and at most 2MP; prepare a ROI")
        if (self.text is None)==(self.example_box is None):
            raise ValueError("Choose exactly one text concept or positive visual exemplar")
        if self.text is not None and (not isinstance(self.text,str) or not self.text.strip()
                or self.text!=self.text.strip() or len(self.text)>256
                or any(unicodedata.category(c).startswith("C") for c in self.text)):
            raise ValueError("Invalid concept text")
        if self.example_box is not None:
            if not isinstance(self.example_box,tuple) or len(self.example_box)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in self.example_box):
                raise ValueError("Invalid visual exemplar")
            Prompts(box=self.example_box).arrays(image)
        if type(self.threshold) not in (int,float) or not math.isfinite(self.threshold) or not .05<=self.threshold<=.95:
            raise ValueError("Invalid concept confidence threshold")

    def evidence(self,image):
        self.validate(image)
        return {"text":self.text,"exampleBox":list(self.example_box) if self.example_box is not None else None,
                "scoreThreshold":float(self.threshold)}

@dataclass(frozen=True)
class ConceptBatch:
    image: ImageIdentity
    category: str
    model: str
    model_sha256: str
    prompt: ConceptPrompt
    proposals: tuple[Proposal,...]

    def validate(self):
        self.prompt.validate(self.image)
        if not isinstance(self.category,str) or not 0<len(self.category)<=128:
            raise ValueError("Invalid selected category")
        if not isinstance(self.model,str) or not 0<len(self.model)<=128 or not re.fullmatch("[0-9a-f]{64}",self.model_sha256):
            raise ValueError("Invalid concept engine identity")
        if not isinstance(self.proposals,tuple) or len(self.proposals)>MAX_INSTANCES:
            raise ValueError("Too many concept instances; narrow concept or increase threshold")
        ids=set(); geometries=set()
        for p in self.proposals:
            if (not isinstance(p,Proposal) or p.image!=self.image or p.category!=self.category or p.model!=self.model
                    or p.model_sha256!=self.model_sha256 or not math.isfinite(p.score)
                    or not self.prompt.threshold<=p.score<=1 or p.proposal_id in ids or p.counts in geometries):
                raise ValueError("Inconsistent concept proposal")
            if coco_stats(p.object(),self.image.width,self.image.height)["area"]<=0:
                raise ValueError("Empty concept instance")
            ids.add(p.proposal_id);geometries.add(p.counts)
        return self

def batch_from_masks(image,category,model,fingerprint,prompt,masks,scores):
    prompt.validate(image)
    masks=np.asarray(masks);scores=np.asarray(scores)
    if masks.ndim==4 and masks.shape[1]==1: masks=masks[:,0]
    if masks.ndim!=3 or masks.shape[1:]!=(image.height,image.width) or scores.shape!=(len(masks),):
        raise ValueError("Concept output dimensions mismatch")
    if len(masks)>MAX_INSTANCES:
        raise ValueError("Too many concept instances; narrow concept or increase threshold")
    if masks.dtype.kind not in "bui" or not np.all((masks==0)|(masks==1)):
        raise ValueError("Concept output must be binary masks")
    if scores.dtype.kind not in "fiu" or not np.isfinite(scores).all() or np.any((scores<0)|(scores>1)):
        raise ValueError("Invalid concept scores")
    rows=[];seen=set()
    for index in sorted(range(len(scores)),key=lambda i:(-float(scores[i]),i)):
        if float(scores[index])<prompt.threshold: raise ValueError("Concept backend violated score threshold")
        if not masks[index].any(): continue
        p=Proposal.from_mask(image,category,masks[index],model,fingerprint,float(scores[index]))
        if p.counts not in seen:
            rows.append(p);seen.add(p.counts)
    return ConceptBatch(image,category,model,fingerprint,prompt,tuple(rows)).validate()
