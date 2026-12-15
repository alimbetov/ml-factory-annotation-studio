"""Bounded forward-only SAM2.1 Tiny video ONNX candidate.

Requires separately extracted learned temporal constants from the pinned Meta
checkpoint. Never substitutes zeros for learned parameters. No DB/UI writes.
Every result is an unaccepted proposal; a lost track stops until re-seeded.
"""
from dataclasses import dataclass
from collections import deque
import hashlib
import io
import math
from pathlib import Path
import re
import numpy as np
from PIL import Image
from .segmentation import ImageIdentity,Prompts,Proposal,consistent_mask,NoConsistentCandidate

MODEL="sam21-tiny-video-onnx"
MAX_TRACKS=4
MAX_FRAMES=300
MEMORY_SLOTS=7
POINTER_SLOTS=16
GRAPH_SHA={
    "vision_encoder.onnx":"98311f41182f40c57cac2522180fff34b53931ce981412ddd8643ec27fb830e3",
    "mask_decoder.onnx":"6e75023b52586314ab1dcf5a49fb9731a983ffe2b7b2a419bd42cd2b2e77effa",
    "memory_attention.onnx":"afd5045a8fe48628d4da49a82b77351a43f7554f1f101a5052ab74aae69e3737",
    "memory_encoder.onnx":"3a97e8ba25180b39e938ab52a0c4d085007b25f3e919f5672d4ecbcdd2ab9ee3",
}
CONSTANTS_SHA="292eac72e80431c796041b4d550405b1b4648e8ef25a7c265ad58859315c8b7b"
# Observed extraction from pinned official Meta checkpoint, actual run 49619289336.
PARAMETERS_SHA="e994f67b427c4e93719905a0f46d45bcebd9ce05cf28fbd508cf52cec621f0da"

def model_fingerprint():
    return hashlib.sha256(("".join(GRAPH_SHA.values())+CONSTANTS_SHA+PARAMETERS_SHA).encode()).hexdigest()

def sha_file(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def checked_array(x,shape):
    x=np.asarray(x)
    if x.shape!=shape or x.dtype!=np.float32 or not np.isfinite(x).all():
        raise ValueError("Invalid temporal tensor: "+str(x.shape)+" expected "+str(shape))
    return x

def pointer_position(distance,normalizer,weight,bias):
    # Same 1D sin/cos convention as pinned upstream; not standard interleaving.
    if distance<=0 or normalizer<=0:raise ValueError("Invalid pointer distance")
    d=np.arange(128,dtype=np.float32)
    div=np.power(np.float32(10000),2*(d//2)/128).astype(np.float32)
    phase=np.float32(distance/normalizer)/div
    pe=np.concatenate([np.sin(phase),np.cos(phase)]).astype(np.float32)
    return (weight@pe+bias).astype(np.float32)

@dataclass(frozen=True)
class Memory:
    index:int
    tokens:np.ndarray
    pos:np.ndarray
    pointer:np.ndarray

class Bank:
    """Keep initial frame plus six recent spatial memories, 15 recent pointers."""
    def __init__(self):
        self.anchor=None
        self.spatial=deque(maxlen=6)
        self.pointers=deque(maxlen=15)
    def append(self,m):
        checked_array(m.tokens,(4096,1,64));checked_array(m.pos,(4096,1,64))
        checked_array(m.pointer,(256,))
        last=self.spatial[-1] if self.spatial else self.anchor
        if last is not None and m.index!=last.index+1:raise ValueError("Nonsequential memory")
        if self.anchor is None:self.anchor=m
        else:
            self.spatial.append(m)
            # Do not keep old spatial arrays merely to retain pointers.
            self.pointers.append((m.index,m.pointer.copy()))
    def inputs(self,index,frame_count,tpos,weight,bias):
        if self.anchor is None or index<=self.anchor.index or not 2<=frame_count<=MAX_FRAMES:
            raise ValueError("Missing temporal anchor")
        previous=self.spatial[-1] if self.spatial else self.anchor
        if index!=previous.index+1:raise ValueError("Temporal gap requires reseed")
        selected=[(self.anchor,6)]+[(m,index-m.index-1) for m in self.spatial]
        if any(not 0<=slot<=6 for _,slot in selected):raise ValueError("Invalid temporal offset")
        # Allocate exactly two final buffers; avoid a temporary positional array
        # per spatial memory followed by a second concatenate allocation.
        memory=np.empty((len(selected)*4096,1,64),np.float32)
        positions=np.empty_like(memory)
        for i,(m,slot) in enumerate(selected):
            sl=slice(i*4096,(i+1)*4096)
            memory[sl]=m.tokens
            np.add(m.pos,tpos[slot].reshape(1,1,64),out=positions[sl])
        pairs=[(self.anchor.index,self.anchor.pointer)]+list(reversed(self.pointers))
        limit=min(frame_count,POINTER_SLOTS)
        pairs=pairs[:limit]
        pointers=np.concatenate([p.reshape(4,1,64) for _,p in pairs],axis=0)
        ppos=np.concatenate([np.repeat(pointer_position(index-i,limit-1,weight,bias).reshape(1,1,64),4,axis=0)
                             for i,_ in pairs],axis=0)
        return {"spatial_memory":memory,"spatial_memory_position_embeddings":positions,
                "pointer_memory":pointers,"pointer_memory_position_embeddings":ppos}

def frame_pixels(identity,png):
    if hashlib.sha256(png).hexdigest()!=identity.sha256 or not 0<identity.width*identity.height<=12_000_000:
        raise ValueError("Canonical frame digest or dimensions")
    with Image.open(io.BytesIO(png)) as im:
        if im.size!=(identity.width,identity.height):raise ValueError("Frame size mismatch")
        x=np.asarray(im.convert("RGB").resize((1024,1024),Image.Resampling.BILINEAR),dtype=np.float32)/255
    x=(x-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
    return np.ascontiguousarray(x.transpose(2,0,1)[None])

def mask_to_frame(logits,identity):
    import cv2
    return (cv2.resize(logits,(identity.width,identity.height),interpolation=cv2.INTER_LINEAR)>0).astype(np.uint8)

class VideoEngine:
    def __init__(self,root,parameters,parameter_sha256,*,threads=4):
        import onnxruntime as ort
        root=Path(root);parameters=Path(parameters)
        if type(threads) is not int or not 1<=threads<=32:raise ValueError("Invalid threads")
        if parameter_sha256!=PARAMETERS_SHA or parameters.is_symlink() or parameters.stat().st_size>100000 or sha_file(parameters)!=parameter_sha256:
            raise ValueError("Temporal parameter digest mismatch")
        for name,expected in {**GRAPH_SHA,"constants.json":CONSTANTS_SHA}.items():
            path=root/name
            if path.is_symlink() or not path.is_file() or sha_file(path)!=expected:raise ValueError("Video pack mismatch: "+name)
        with np.load(parameters,allow_pickle=False) as data:
            self.no_mem=checked_array(data["no_mem"],(256,)).copy()
            self.tpos=checked_array(data["tpos"],(7,64)).copy()
            self.weight=checked_array(data["pointer_weight"],(64,256)).copy()
            self.bias=checked_array(data["pointer_bias"],(64,)).copy()
        self.fingerprint=model_fingerprint()
        self.sessions={}
        for name in GRAPH_SHA:
            opts=ort.SessionOptions();opts.intra_op_num_threads=threads;opts.inter_op_num_threads=1
            session=ort.InferenceSession(str(root/name),sess_options=opts,providers=["CPUExecutionProvider"])
            if session.get_providers()!=["CPUExecutionProvider"]:raise ValueError("CPU required")
            self.sessions[name]=session
    def run(self,name,values,*,outputs=None):
        s=self.sessions[name+".onnx"]
        if {n.name for n in s.get_inputs()}!=set(values):raise ValueError("Graph input mismatch: "+name)
        available=[n.name for n in s.get_outputs()]
        names=available if outputs is None else list(outputs)
        if not names or len(set(names))!=len(names) or not set(names)<=set(available):
            raise ValueError("Unknown graph outputs: "+name)
        result=dict(zip(names,s.run(names,values)))
        if any(not np.isfinite(v).all() for v in result.values()):raise ValueError("Nonfinite graph output")
        return result
    def encode(self,identity,png):
        return self.run("vision_encoder",{"pixel_values":frame_pixels(identity,png)},
                        outputs=("feats0","feats1","feats2","pos2"))
    def step(self,identity,features,bank,index,frame_count,prompt=None):
        raw=checked_array(features["feats2"],(1,256,64,64))
        if prompt is not None:
            if bank.anchor is not None:raise ValueError("Reseed with a new bank")
            prompt.arrays(identity)
            items=list(prompt.points)
            if prompt.box is not None:
                l,t,r,b=prompt.box;items=[(l,t,2),(r,b,3)]+items
            else:items.append((0,0,-1))
            coords=np.array([[(x*1024/identity.width,y*1024/identity.height) for x,y,_ in items]],np.float32).reshape(1,1,-1,2)
            labels=np.array([[[l for _,_,l in items]]],np.int32)
            conditioned=raw+self.no_mem.reshape(1,256,1,1)
        else:
            memory=bank.inputs(index,frame_count,self.tpos,self.weight,self.bias)
            pos=checked_array(features["pos2"],(1,256,64,64))
            current=lambda x:np.ascontiguousarray(x.reshape(1,256,4096).transpose(2,0,1))
            out=self.run("memory_attention",{"current_vision_features":current(raw),
                "current_vision_position_embeddings":current(pos),**memory})
            conditioned=checked_array(out["conditioned_features"],(1,1,4096,256)).reshape(4096,1,256).transpose(1,2,0).reshape(1,256,64,64).copy()
            coords=np.zeros((1,1,1,2),np.float32);labels=np.full((1,1,1),-1,np.int32)
        out=self.run("mask_decoder",{"feats0":features["feats0"],"feats1":features["feats1"],
            "feats2":conditioned,"input_points":coords,"input_labels":labels})
        scores=out["iou_scores"].reshape(-1)
        high=out["high_res_masks"]
        if high.ndim!=4 or high.shape[0]!=1 or high.shape[2:]!=(1024,1024) or high.shape[1] not in (1,len(scores)) or not len(scores):
            raise ValueError("Unexpected video decoder masks")
        best=int(np.argmax(scores));logits=high[0,0 if high.shape[1]==1 else best]
        obj=out["object_score_logits"].reshape(-1)
        if len(obj)!=1:raise ValueError("Unexpected object score")
        # Never auto-propagate a lost object or alternative mask with unmatched pointer.
        mask=mask_to_frame(logits,identity)
        if obj[0]<=0 or not mask.any() or (prompt is not None and not consistent_mask(mask,identity,prompt)):
            raise NoConsistentCandidate("Track lost or seed inconsistent; human reseed required")
        pointer=checked_array(out["object_pointer"].reshape(-1),(256,))
        mem=self.run("memory_encoder",{"vision_features":raw,"pred_masks_high_res":logits[None,None],
            "object_score_logits":obj.reshape(1,1).astype(np.float32),"is_mask_from_pts":np.array([prompt is not None],bool)})
        bank.append(Memory(index,mem["memory_tokens"],mem["memory_pos_enc"],pointer))
        return mask,float(scores[best]),float(obj[0])

class ForwardSession:
    """Independent per-object memory, shared image encoding, bounded forward session."""
    def __init__(self,engine,source_sha,frame_count,seeds):
        if not re.fullmatch("[0-9a-f]{64}",source_sha) or type(frame_count) is not int or not 2<=frame_count<=MAX_FRAMES:
            raise ValueError("Invalid source session")
        if not isinstance(seeds,dict) or not 1<=len(seeds)<=MAX_TRACKS:raise ValueError("Track count")
        for key,value in seeds.items():
            if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}",key):
                raise ValueError("Invalid track identity")
            if not isinstance(value,(tuple,list)) or len(value)!=2 or not isinstance(value[0],str) or not 0<len(value[0])<=128 or not isinstance(value[1],Prompts):
                raise ValueError("Invalid track seed")
        self.engine=engine;self.source_sha=source_sha;self.frame_count=frame_count;self.index=0
        self.seeds={k:(category,Prompts(tuple(tuple(p) for p in prompt.points),tuple(prompt.box) if prompt.box is not None else None))
                    for k,(category,prompt) in seeds.items()}
        self.banks={k:Bank() for k in seeds};self.lost=set();self.size=None;self.seen_assets=set()
        self.previous_pts=None;self.failed=False
    def predict_frame(self,source_sha,pts,identity,png):
        if self.failed or source_sha!=self.source_sha or self.index>=self.frame_count or type(pts) is not int or (self.previous_pts is not None and pts<=self.previous_pts):
            raise ValueError("Stale source, time or failed session")
        if not isinstance(identity,ImageIdentity) or not identity.asset_id or identity.asset_id in self.seen_assets or type(identity.revision) is not int or identity.revision<0:
            raise ValueError("Invalid or repeated frame identity")
        size=(identity.width,identity.height)
        if self.size is not None and size!=self.size:raise ValueError("Frame dimensions changed")
        if self.index==0:
            for _,prompt in self.seeds.values():prompt.arrays(identity)
        self.size=size
        result={}
        try:
            # A lost track cannot silently reappear or switch to a distractor.
            # When every track is lost, validate frame identity but skip inference.
            if len(self.lost)==len(self.seeds):
                if hashlib.sha256(png).hexdigest()!=identity.sha256:raise ValueError("Canonical frame digest")
                with Image.open(io.BytesIO(png)) as im:
                    if im.size!=size or im.format!="PNG":raise ValueError("Canonical frame size/format")
                    im.verify()
                self.seen_assets.add(identity.asset_id)
                self.previous_pts=pts;self.index+=1
                return dict.fromkeys(self.seeds)
            features=self.engine.encode(identity,png)
            for track,(category,prompt) in self.seeds.items():
                if track in self.lost:
                    result[track]=None;continue
                try:
                    mask,score,presence=self.engine.step(identity,features,self.banks[track],self.index,self.frame_count,prompt if self.index==0 else None)
                    result[track]=Proposal.from_mask(identity,category,mask,MODEL,self.engine.fingerprint,score)
                except NoConsistentCandidate:
                    self.lost.add(track);result[track]=None
            self.seen_assets.add(identity.asset_id)
            self.previous_pts=pts;self.index+=1
            return result
        except BaseException:
            self.failed=True
            raise
