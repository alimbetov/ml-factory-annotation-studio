"""Experimental official MobileSAM adapter, local CPU, restricted tensor-only load."""
import io
import time
import numpy as np
from PIL import Image
from .images import digest
from .segmentation import Proposal,consistent_mask,NoConsistentCandidate
from .segmentation_registry import verify_weights

MOBILE_CODE_COMMIT="f706ad9c4eb7f219c00d9050e46328518ffb65d2"

class MobileCpu:
    def __init__(self,spec,checkpoint,threads=4):
        import torch
        from mobile_sam import sam_model_registry,SamPredictor
        path=verify_weights(spec,checkpoint)
        torch.set_num_threads(threads)
        self.spec=spec
        self.torch=torch
        start=time.perf_counter()
        model=sam_model_registry["vit_t"](checkpoint=None)
        # Avoid upstream unrestricted torch.load.
        with path.open("rb") as stream:
            state=torch.load(stream,map_location="cpu",weights_only=True)
        model.load_state_dict(state,strict=True)
        self.predictor=SamPredictor(model.to("cpu").eval())
        self.load_ms=(time.perf_counter()-start)*1000
        self.identity=self.last=self.logits=None

    def set_image(self,identity,png):
        if digest(png)!=identity.sha256:
            raise ValueError("Canonical image SHA-256 mismatch")
        if identity==self.identity:
            return 0.0
        self.identity=self.last=self.logits=None
        if not 0<identity.width*identity.height<=60_000_000:
            raise ValueError("Image size limit")
        with Image.open(io.BytesIO(png)) as image:
            if image.size!=(identity.width,identity.height):
                raise ValueError("Image dimensions mismatch")
            rgb=np.asarray(image.convert("RGB"))
        start=time.perf_counter()
        with self.torch.inference_mode():
            self.predictor.set_image(rgb)
        self.identity=identity
        return (time.perf_counter()-start)*1000

    def predict(self,identity,category,prompts,refine=None):
        if identity!=self.identity:
            raise ValueError("Stale or unset embedding")
        coords,labels,box=prompts.arrays(identity)
        if refine is not None and (self.last is None or self.last.proposal_id!=refine or self.last.category!=category):
            raise ValueError("Stale refinement")
        previous=self.logits if refine is not None else None
        self.last=self.logits=None
        with self.torch.inference_mode():
            masks,scores,logits=self.predictor.predict(point_coords=coords,point_labels=labels,
                box=box,mask_input=previous,multimask_output=refine is None,return_logits=False)
        if (masks.ndim!=3 or masks.shape[1:]!=(identity.height,identity.width)
            or scores.shape!=(len(masks),) or logits.shape!=(len(masks),256,256)
            or not np.isfinite(scores).all() or not np.isfinite(logits).all()
            or not np.all((masks==0)|(masks==1))):
            raise ValueError("Invalid MobileSAM output")
        candidates=[i for i in range(len(masks)) if consistent_mask(masks[i],identity,prompts)]
        if not candidates:
            raise NoConsistentCandidate("No nonempty candidate consistent with point prompts")
        i=max(candidates,key=lambda j:scores[j])
        proposal=Proposal.from_mask(identity,category,masks[i].astype(np.uint8),
                                     self.spec.id,self.spec.weight_sha256,scores[i])
        self.last,self.logits=proposal,logits[i:i+1].copy()
        return proposal
