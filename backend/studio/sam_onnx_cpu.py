"""Experimental split SAM 2.1 FP32 ONNX adapter; no torch import.
Local engineering bundles only, not admitted to the desktop model registry.
"""
from __future__ import annotations
import hashlib
import io
import json
import time
from pathlib import Path
import numpy as np
from PIL import Image
from .images import digest
from .sam_cpu import MODELS,SAM_CODE_COMMIT
from .segmentation import Proposal,consistent_mask,NoConsistentCandidate

FEATURES={"high_res_0":(1,32,256,256),"high_res_1":(1,64,128,128),
          "image_embed":(1,256,64,64)}
GRAPH_NAMES=("encoder.onnx","decoder.onnx")
DECODER_INPUTS=set(FEATURES)|{"point_coords","point_labels","mask_input","has_mask"}
MEAN=np.array([.485,.456,.406],np.float32)[None,:,None,None]
STD=np.array([.229,.224,.225],np.float32)[None,:,None,None]


def require(ok,message):
    if not ok: raise ValueError(message)


def file_sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()


def load_bundle(root,expected_manifest_sha):
    root=Path(root)
    require(root.is_dir() and not root.is_symlink(),"Invalid model bundle directory")
    path=root/"manifest.json"
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=65536,"Invalid manifest")
    raw=path.read_bytes()
    require(digest(raw)==expected_manifest_sha,"Bundle manifest SHA mismatch")
    from .project_taxonomy import _unique,_invalid_constant
    m=json.loads(raw,object_pairs_hook=_unique,parse_constant=_invalid_constant)
    require(set(m)=={"schema","variant","sourceCommit","checkpointSha256","opset","exporter","graphs"} and
            m["schema"]=="SAM21_ONNX_SPLIT_FP32_1" and m["variant"] in MODELS and
            m["sourceCommit"]==SAM_CODE_COMMIT and m["checkpointSha256"]==MODELS[m["variant"]][2] and
            m["opset"]==17 and isinstance(m["exporter"],dict),"Unsupported bundle manifest")
    require(set(m["graphs"])==set(GRAPH_NAMES),"Unexpected graph files")
    for name in GRAPH_NAMES:
        path=root/name
        entry=m["graphs"][name]
        require(set(entry)=={"sha256","sizeBytes"} and path.is_file() and not path.is_symlink() and
                type(entry["sizeBytes"]) is int and 0<entry["sizeBytes"]<=512*1024*1024 and
                path.stat().st_size==entry["sizeBytes"] and file_sha(path)==entry["sha256"],
                "Graph checksum/size mismatch")
    require({p.name for p in root.iterdir()}=={"manifest.json",*GRAPH_NAMES},
            "Unexpected bundle contents or external tensor files")
    return m


def preprocess(identity,png):
    require(digest(png)==identity.sha256 and 0<identity.width*identity.height<=60_000_000,
            "Canonical image integrity/size")
    with Image.open(io.BytesIO(png)) as im:
        require(im.size==(identity.width,identity.height),"Canonical dimensions")
        rgb = im.convert("RGB")
    # Resize one float plane at a time and normalize directly in the NCHW buffer.
    tensor = np.empty((1, 3, 1024, 1024), dtype=np.float32)
    for index, channel in enumerate("RGB"):
        plane = np.asarray(rgb.getchannel(channel), dtype=np.float32)
        plane /= np.float32(255)
        resized = Image.fromarray(plane).resize((1024, 1024), Image.Resampling.BILINEAR)
        np.subtract(np.asarray(resized), MEAN[0, index, 0, 0], out=tensor[0, index])
        tensor[0, index] /= STD[0, index, 0, 0]
    return tensor


def prompt_arrays(identity,prompts):
    coords,labels,box=prompts.arrays(identity)
    items=[];types=[]
    if box is not None:
        items.extend(box.reshape(2,2).tolist());types.extend([2,3])
    if coords is not None:
        items.extend(coords.tolist());types.extend(labels.tolist())
    # Official predictor always pads merged points because boxes=None at encoder.
    items.append([0,0]);types.append(-1)
    points=np.asarray(items,np.float32)[None]
    points[...,0]=points[...,0]/identity.width*1024
    points[...,1]=points[...,1]/identity.height*1024
    return points,np.asarray(types,np.int32)[None]


def resize_logits(logits,h,w):
    """align_corners=False, no antialias (official mask postprocess)."""
    y=(np.arange(h,dtype=np.float32)+.5)*np.float32(256/h)-.5
    x=(np.arange(w,dtype=np.float32)+.5)*np.float32(256/w)-.5
    y=np.clip(y,0,255);x=np.clip(x,0,255)
    y0=y.astype(np.int32);x0=x.astype(np.int32)
    y1=np.minimum(y0+1,255);x1=np.minimum(x0+1,255)
    wy=(y-y0).astype(np.float32);wx=(x-x0).astype(np.float32)
    # Bounded row blocks avoid multiple full-resolution floating arrays.
    result=np.empty((h,w),np.uint8)
    for start in range(0,h,64):
        sl=slice(start,min(start+64,h))
        top=logits[y0[sl,None],x0[None,:]]*(1-wx)+logits[y0[sl,None],x1[None,:]]*wx
        bottom=logits[y1[sl,None],x0[None,:]]*(1-wx)+logits[y1[sl,None],x1[None,:]]*wx
        result[sl]=(top*(1-wy[sl,None])+bottom*wy[sl,None])>0
    return result


class SamOnnxCpu:
    def __init__(self,root,manifest_sha,threads=4,*,arena=True,memory_pattern=True,optimization="all"):
        import onnxruntime as ort
        require(type(threads) is int and 1<=threads<=32,"Invalid threads")
        root=Path(root)
        self.manifest=load_bundle(root,manifest_sha)
        self.model="sam21-"+self.manifest["variant"]+"-onnx-fp32"
        self.model_sha=manifest_sha
        require(type(arena) is bool and type(memory_pattern) is bool,"Invalid memory options")
        levels={"all":ort.GraphOptimizationLevel.ORT_ENABLE_ALL,
                "extended":ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
                "basic":ort.GraphOptimizationLevel.ORT_ENABLE_BASIC}
        require(optimization in levels,"Invalid graph optimization")
        options=ort.SessionOptions();options.intra_op_num_threads=threads
        options.inter_op_num_threads=1
        options.enable_cpu_mem_arena=arena
        options.enable_mem_pattern=memory_pattern
        options.graph_optimization_level=levels[optimization]
        start=time.perf_counter()
        self.encoder=ort.InferenceSession(str(root/"encoder.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
        self.decoder=ort.InferenceSession(str(root/"decoder.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
        require({i.name for i in self.encoder.get_inputs()}=={"image"} and
                {o.name for o in self.encoder.get_outputs()}==set(FEATURES) and
                {i.name for i in self.decoder.get_inputs()}==DECODER_INPUTS and
                {o.name for o in self.decoder.get_outputs()}=={"low_res_masks","scores"},"Unexpected graph signature")
        self.load_ms=(time.perf_counter()-start)*1000
        self.image=self.features=self.last=self.logits=None
        self.encoder_runs=0

    def set_image(self,identity,png):
        require(digest(png)==identity.sha256,"Canonical image SHA mismatch")
        if identity==self.image: return 0.
        self.image=self.features=self.last=self.logits=None
        start=time.perf_counter()
        data=self.encoder.run(list(FEATURES),{"image":preprocess(identity,png)})
        require(all(v.shape==FEATURES[k] and v.dtype==np.float32 and np.isfinite(v).all()
                    for k,v in zip(FEATURES,data)),"Invalid encoder outputs")
        self.features=dict(zip(FEATURES,data));self.image=identity;self.encoder_runs+=1
        return (time.perf_counter()-start)*1000

    def predict(self,identity,category,prompts,refine=None):
        require(identity==self.image and self.features is not None,"Stale or unset embedding")
        points,labels=prompt_arrays(identity,prompts)
        require(refine is None or (self.last is not None and refine==self.last.proposal_id
                                    and category==self.last.category),"Stale refinement")
        mask_input=self.logits if refine is not None else np.zeros((1,1,256,256),np.float32)
        self.last=self.logits=None
        masks,scores=self.decoder.run(["low_res_masks","scores"],dict(self.features,
             point_coords=points,point_labels=labels,mask_input=mask_input,
             has_mask=np.array([float(refine is not None)],np.float32)))
        require(masks.shape==(1,4,256,256) and scores.shape==(1,4) and
                np.isfinite(masks).all() and np.isfinite(scores).all(),"Invalid decoder outputs")
        # Same preferred mode and complementary fallback as the official
        # Torch adapter. All candidates must satisfy the original prompts.
        multi=sorted((1,2,3),key=lambda i:-scores[0,i])
        indices=[0]+multi if refine is not None else multi+[0]
        for i in indices:
            mask=resize_logits(masks[0,i],identity.height,identity.width)
            if consistent_mask(mask,identity,prompts):
                proposal=Proposal.from_mask(identity,category,mask,self.model,self.model_sha,scores[0,i])
                self.last=proposal;self.logits=np.clip(masks[:,i:i+1],-32,32).copy()
                return proposal
        raise NoConsistentCandidate("No nonempty candidate consistent with point prompts")
