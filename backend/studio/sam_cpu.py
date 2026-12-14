"""Official SAM 2.1 image predictor, optional local CPU runtime only."""
from __future__ import annotations

import hashlib
import io
import time
from pathlib import Path
import numpy as np
from PIL import Image

from .images import digest
from .segmentation import Proposal,consistent_mask,NoConsistentCandidate

SAM_CODE_COMMIT = "2b90b9f5ceec907a1c18123530e92e794ad901a4"
MODELS = {
    "tiny": ("configs/sam2.1/sam2.1_hiera_t.yaml", "sam2.1_hiera_tiny.pt",
             "7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69",
             "https://huggingface.co/facebook/sam2.1-hiera-tiny/resolve/ad429d648aafb089fac35b0acc4c0390207e8189/sam2.1_hiera_tiny.pt"),
    "small": ("configs/sam2.1/sam2.1_hiera_s.yaml", "sam2.1_hiera_small.pt",
              "6d1aa6f30de5c92224f8172114de081d104bbd23dd9dc5c58996f0cad5dc4d38",
              "https://huggingface.co/facebook/sam2.1-hiera-small/resolve/e07df6aa19f5c6545121551bf89957b7663ee715/sam2.1_hiera_small.pt"),
}


def verify_checkpoint(path, model):
    if model not in MODELS:
        raise ValueError("Unsupported SAM variant")
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Missing checkpoint or symbolic link")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != MODELS[model][2]:
        raise ValueError("Checkpoint SHA-256 mismatch")
    return path


class SamCpu:
    """One instance per serialized worker; embeddings and refinement are image-bound."""
    def __init__(self, model, checkpoint, threads=4):
        path = verify_checkpoint(checkpoint, model)
        import torch
        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor
        if not 1 <= threads <= 32:
            raise ValueError("Invalid CPU thread count")
        torch.set_num_threads(threads)
        self.torch = torch
        self.model = model
        self.model_sha = MODELS[model][2]
        start = time.perf_counter()
        # No CUDA extension and no optional hole-filling postprocessing.
        self.predictor = SAM2ImagePredictor(build_sam2(MODELS[model][0], str(path),
                                                        device="cpu", apply_postprocessing=False))
        self.load_ms = (time.perf_counter()-start)*1000
        self.image = None
        self.last = None
        self.logits = None

    def set_image(self, identity, png):
        if digest(png) != identity.sha256:
            raise ValueError("Canonical image SHA-256 mismatch")
        if identity == self.image:
            return 0.0
        self.image = self.last = self.logits = None
        with Image.open(io.BytesIO(png)) as image:
            if image.size != (identity.width, identity.height):
                raise ValueError("Image dimensions mismatch")
            rgb = np.array(image.convert("RGB"))
        start = time.perf_counter()
        with self.torch.inference_mode():
            self.predictor.set_image(rgb)
        self.image = identity
        return (time.perf_counter()-start)*1000

    def predict(self, identity, category, prompts, refine=None):
        if self.image != identity:
            raise ValueError("Stale or unset embedding")
        coords, labels, box = prompts.arrays(identity)
        if refine is not None and (self.last is None or refine != self.last.proposal_id
                                   or category != self.last.category):
            raise ValueError("Stale refinement")
        mask_input = self.logits if refine is not None else None
        self.last = self.logits = None
        # Prefer the original official predictor mode. Only if no candidate
        # satisfies every original point, try the complementary decoder head
        # with the same image, prompts and refinement logits. Never relax prompts.
        for multimask in (refine is None, refine is not None):
            with self.torch.inference_mode():
                masks, scores, logits = self.predictor.predict(point_coords=coords, point_labels=labels,
                    box=box, mask_input=mask_input, multimask_output=multimask, return_logits=False)
            if masks.ndim != 3 or masks.shape[1:] != (identity.height,identity.width):
                raise ValueError("Invalid predictor mask shape")
            if (scores.shape != (len(masks),) or logits.shape != (len(masks),256,256)
                    or not np.isfinite(scores).all() or not np.isfinite(logits).all()
                    or not np.all((masks == 0) | (masks == 1))):
                raise ValueError("Invalid predictor outputs")
            candidates = [i for i in range(len(masks)) if consistent_mask(masks[i],identity,prompts)]
            if candidates:
                idx = max(candidates,key=lambda i: scores[i])
                proposal = Proposal.from_mask(identity, category, masks[idx].astype(np.uint8),
                                              self.model,self.model_sha,scores[idx])
                self.last, self.logits = proposal, logits[idx:idx+1].copy()
                return proposal
        raise NoConsistentCandidate("No nonempty candidate consistent with point prompts")
