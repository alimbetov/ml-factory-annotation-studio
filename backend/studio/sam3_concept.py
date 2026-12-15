"""Opt-in source developer SAM3 image adapter; not a commercial admission.

Requires a separately provisioned, trusted local checkout and checkpoint.
No downloads, no CPU fallback, no video/3.1 substitution.
"""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import subprocess

from .concept_segmentation import SAM3_CODE_REVISION,SAM3_MODEL,batch_from_masks

def verify_runtime_inputs(source,checkpoint,expected_sha):
    if not re.fullmatch("[0-9a-f]{64}",expected_sha):
        raise ValueError("Provide independently verified SAM3 checkpoint SHA-256")
    source=Path(source).resolve(strict=True);checkpoint=Path(checkpoint)
    if checkpoint.is_symlink() or not checkpoint.is_file():
        raise ValueError("Select trusted local SAM3 checkpoint file")
    def git(*args):
        return subprocess.check_output(["git","-C",str(source),*args],text=True,timeout=15).strip()
    if git("rev-parse","HEAD")!=SAM3_CODE_REVISION or git("status","--porcelain","--untracked-files=normal"):
        raise ValueError("SAM3 source must be clean and pinned to "+SAM3_CODE_REVISION)
    spec=importlib.util.find_spec("sam3")
    if spec is None or spec.origin is None or Path(spec.origin).resolve()!=source/"sam3"/"__init__.py":
        raise ValueError("Install the pinned SAM3 checkout in the separate developer environment")
    with checkpoint.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=expected_sha:
            raise ValueError("SAM3 checkpoint SHA-256 mismatch")
    return checkpoint.resolve(strict=True)

class Sam3Concept:
    def __init__(self,source,checkpoint,expected_sha,license_ack):
        if license_ack!="2025-11-19":
            raise ValueError("Review Meta SAM License and explicitly acknowledge it before developer evaluation")
        self.checkpoint=verify_runtime_inputs(source,checkpoint,expected_sha)
        self.fingerprint=expected_sha
        os.environ["HF_HUB_OFFLINE"]="1"
        os.environ["TRANSFORMERS_OFFLINE"]="1"
        import torch
        if not torch.cuda.is_available() or torch.version.cuda is None:
            raise ValueError("SAM3 qualification requires a CUDA GPU; no automatic CPU fallback")
        from sam3.model_builder import build_sam3_image_model
        from sam3.model.sam3_image_processor import Sam3Processor
        self.torch=torch
        self.model=build_sam3_image_model(device="cuda",checkpoint_path=str(self.checkpoint),load_from_HF=False,eval_mode=True)
        self.processor_type=Sam3Processor

    def predict_concepts(self,identity,png,category,prompt):
        from PIL import Image
        prompt.validate(identity)
        if hashlib.sha256(png).hexdigest()!=identity.sha256:
            raise ValueError("Canonical SAM3 image digest mismatch")
        with Image.open(io.BytesIO(png)) as im:
            if im.size!=(identity.width,identity.height):raise ValueError("Canonical SAM3 dimensions mismatch")
            image=im.convert("RGB")
        processor=self.processor_type(self.model,device="cuda",confidence_threshold=float(prompt.threshold))
        with self.torch.inference_mode():
            state=processor.set_image(image)
            if prompt.text is not None:
                state=processor.set_text_prompt(prompt=prompt.text,state=state)
            else:
                x0,y0,x1,y1=prompt.example_box;w,h=identity.width,identity.height
                box=[(x0+x1)/(2*w),(y0+y1)/(2*h),(x1-x0)/w,(y1-y0)/h]
                state=processor.add_geometric_prompt(box=box,label=True,state=state)
            # Explicit upstream output contract: N x 1 x H x W, binary masks.
            masks=state["masks"].detach().cpu().numpy()
            scores=state["scores"].detach().float().cpu().numpy()
        return batch_from_masks(identity,category,SAM3_MODEL,self.fingerprint,prompt,masks,scores)
