"""EfficientSAM Model Zoo ONNX candidate, CPU only, no implicit downloads.
The upstream graph is monolithic; set_image caches preprocessed pixels, NOT embeddings.
"""
import io
import time
import numpy as np
from PIL import Image
from .images import digest
from .segmentation import Proposal
from .segmentation_registry import verify_weights

INPUTS={"batched_images","batched_point_coords","batched_point_labels"}
OUTPUTS=["output_masks","iou_predictions"]

def prompt_tensors(identity,prompts,label_rank=4):
    prompts.arrays(identity)
    items=list(prompts.points)
    if prompts.box is not None:
        x0,y0,x1,y1=prompts.box
        items.extend([(x0,y0,2),(x1,y1,3)])
    if len(items)>6:
        raise ValueError("EfficientSAM supports six prompt slots including box corners")
    if prompts.box is None and not any(p[2]==1 for p in items):
        raise ValueError("At least one positive point or box is required")
    coords=np.zeros((1,1,6,2),np.float32)
    labels=np.full((1,1,6),-1,np.float32)
    for index,(x,y,label) in enumerate(items):
        coords[0,0,index]=(x*1024/identity.width,y*1024/identity.height)
        labels[0,0,index]=label
    if label_rank==4:
        labels=labels[...,None]
    elif label_rank!=3:
        raise ValueError("Unsupported label tensor rank")
    return coords,labels

def select_mask(identity,prompts,logits,scores):
    if (logits.ndim!=5 or logits.shape[:2]!=(1,1) or
        scores.shape!=(1,1,logits.shape[2]) or not np.isfinite(logits).all()
        or not np.isfinite(scores).all()):
        raise ValueError("Invalid ONNX output tensors")
    for i in np.argsort(-scores[0,0],kind="stable"):
        binary=(logits[0,0,i]>=0).astype(np.uint8)
        mask=np.asarray(Image.fromarray(binary).resize((identity.width,identity.height),
                        Image.Resampling.NEAREST),dtype=np.uint8)
        if mask.any() and all(int(mask[int(y),int(x)])==label for x,y,label in prompts.points):
            return mask,float(scores[0,0,i])
    raise ValueError("No nonempty candidate consistent with point prompts")

class EfficientCpu:
    def __init__(self,spec,checkpoint,threads=4):
        import onnxruntime as ort
        path=verify_weights(spec,checkpoint)
        options=ort.SessionOptions()
        options.intra_op_num_threads=threads
        options.inter_op_num_threads=1
        start=time.perf_counter()
        self.session=ort.InferenceSession(str(path),sess_options=options,providers=["CPUExecutionProvider"])
        self.load_ms=(time.perf_counter()-start)*1000
        self.spec=spec
        inputs={i.name:i for i in self.session.get_inputs()}
        if set(inputs)!=INPUTS or not set(OUTPUTS)<=set(o.name for o in self.session.get_outputs()):
            raise ValueError("Unexpected ONNX graph signature")
        if any(i.type!="tensor(float)" for i in inputs.values()):
            raise ValueError("Unexpected ONNX input dtype")
        self.label_rank=len(inputs["batched_point_labels"].shape)
        if self.label_rank not in (3,4):
            raise ValueError("Unexpected label shape")
        self.identity=None
        self.pixels=None

    def set_image(self,identity,png):
        if digest(png)!=identity.sha256:
            raise ValueError("Canonical image SHA-256 mismatch")
        if identity==self.identity:
            return 0.0
        self.identity=self.pixels=None
        start=time.perf_counter()
        if not 0<identity.width*identity.height<=60_000_000:
            raise ValueError("Image size limit")
        with Image.open(io.BytesIO(png)) as im:
            if im.size!=(identity.width,identity.height):
                raise ValueError("Image dimensions mismatch")
            rgb=im.convert("RGB").resize((1024,1024),Image.Resampling.BILINEAR)
            self.pixels=np.ascontiguousarray(np.asarray(rgb,dtype=np.float32).transpose(2,0,1)[None]/255)
        self.identity=identity
        return (time.perf_counter()-start)*1000

    def predict(self,identity,category,prompts,refine=None):
        if self.identity!=identity:
            raise ValueError("Stale or unset image")
        if refine is not None:
            raise ValueError("Resubmit complete prompts; no private refinement state")
        coords,labels=prompt_tensors(identity,prompts,self.label_rank)
        logits,scores=self.session.run(OUTPUTS,{"batched_images":self.pixels,
                "batched_point_coords":coords,"batched_point_labels":labels})
        mask,score=select_mask(identity,prompts,logits,scores)
        return Proposal.from_mask(identity,category,mask,self.spec.id,self.spec.weight_sha256,score)
