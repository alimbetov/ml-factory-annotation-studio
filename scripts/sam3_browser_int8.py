"""Pinned third-party SAM3 Browser INT8 evaluation; no product admission.

Explicit acquisition only. Three graph digests from published HF LFS pointers.
Tokenizer Git blob identity is obtained from the exact pinned tree and verified
against downloaded bytes. No reliance on mutable main or user-entered digest.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.request
import numpy as np
from PIL import Image

REPO="rusen/sam3-browser-int8"
REV="970196bb75edfbcdab59567ee017673a4c53adc7"
GRAPH_SHA={
    "sam3_image_encoder.onnx":"0bd6d454c60f4bdbd6fbeb61f622b78a489d01cf3830f9e49c7cd2584020cc6a",
    "sam3_language_encoder.onnx":"5485609079523a2f827e2e6f239a9a0e72cced13d546d79413c41869e0df4170",
    "sam3_decoder.onnx":"952cbb57d0ffe7a634a007ad72a4843a738a4998d45c720ebfb7fda2acc68a2d",
}
TOKENIZER="clip_tokenizer.json"
TOKENIZER_SHA="45e4dfcddacd48e2a791bbfc6e854aa4907a58b3e1c09f23898f24bc35cfae5c"
LIMIT=1_000_000_000

def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def git_blob(raw):
    return hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()

def check_files(root,metadata):
    if metadata.get("revision")!=REV or metadata.get("repo")!=REPO:
        raise ValueError("Model revision mismatch")
    token=metadata["tokenizerGitBlob"]
    if not re.fullmatch("[0-9a-f]{40}",token):raise ValueError("Tokenizer Git identity missing")
    result={}
    for name in (*GRAPH_SHA,TOKENIZER):
        f=root/name
        if f.is_symlink() or not f.is_file() or not 0<f.stat().st_size<=LIMIT:
            raise ValueError("Invalid artifact: "+name)
        actual=digest(f)
        if name in GRAPH_SHA and actual!=GRAPH_SHA[name]:raise ValueError("Graph digest mismatch: "+name)
        if name==TOKENIZER and (actual!=TOKENIZER_SHA or f.stat().st_size>4_000_000 or git_blob(f.read_bytes())!=token):
            raise ValueError("Tokenizer blob mismatch")
        result[name]={"sha256":actual,"bytes":f.stat().st_size}
    if sum(x["bytes"] for x in result.values())>LIMIT:raise ValueError("Pack exceeds decimal 1GB")
    return result

def download(root):
    root.mkdir(parents=True,exist_ok=False)
    api=f"https://huggingface.co/api/models/{REPO}/tree/{REV}"
    with urllib.request.urlopen(api,timeout=60) as f:
        tree=json.loads(f.read(2_000_000))
    token=next(x for x in tree if x["path"]==TOKENIZER)
    oid=token["oid"]
    if not re.fullmatch("[0-9a-f]{40}",oid):raise ValueError("Missing pinned tokenizer blob identity")
    meta={"repo":REPO,"revision":REV,"tokenizerGitBlob":oid}
    for name in (*GRAPH_SHA,TOKENIZER):
        entry=next(x for x in tree if x["path"]==name)
        size=entry["size"]
        if type(size) is not int or not 0<size<=LIMIT:raise ValueError("Artifact size limit")
        if name in GRAPH_SHA and entry.get("lfs",{}).get("oid")!=GRAPH_SHA[name]:
            raise ValueError("Published LFS pointer changed: "+name)
        with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{REV}/{name}",timeout=120) as src,(root/name).open("xb") as dst:
            total=0
            while chunk:=src.read(1024*1024):
                total+=len(chunk)
                if total>size:raise ValueError("Artifact exceeds pinned size")
                dst.write(chunk)
            if total!=size:raise ValueError("Truncated artifact")
        print("ACQUIRED",name,size,flush=True)
    meta["files"]=check_files(root,meta)
    (root/"pack.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")
    return meta

class ClipBPE:
    """English concept tokenizer using the publisher's vocabulary and merge ranks.
    No dummy/zero fallback; reject unsupported over-length text.
    """
    def __init__(self,path):
        data=json.loads(path.read_text(encoding="utf-8"))
        self.encoder=data["encoder"]
        self.bytes={int(k):v for k,v in data["byte_encoder"].items()}
        self.ranks={tuple(x.split() if isinstance(x,str) else x):i for i,x in enumerate(data["merges"])}
        if set(self.bytes)!=set(range(256)) or len(self.ranks)<48000 or not all(type(v) is int for v in self.encoder.values()):
            raise ValueError("Invalid CLIP vocabulary")
    def encode(self,text):
        if not isinstance(text,str) or not text.strip() or len(text)>256 or not text.isascii():
            raise ValueError("Evaluation supports nonempty English ASCII concepts only")
        words=re.findall(r"'(?:s|t|re|ve|m|ll|d)|[a-z]+|[0-9]|[^\s\w]+",text.lower(),flags=re.ASCII)
        # underscore belongs to punctuation under CLIP rules
        words=re.findall(r"'(?:s|t|re|ve|m|ll|d)|[a-z]+|[0-9]|[^\sa-z0-9]+",text.lower())
        ids=[49406]
        for word in words:
            symbols=[self.bytes[b] for b in word.encode("utf-8")]
            symbols[-1]+="</w>"
            while len(symbols)>1:
                pairs=list(zip(symbols,symbols[1:]))
                best=min(pairs,key=lambda p:self.ranks.get(p,float("inf")))
                if best not in self.ranks:break
                merged=[];i=0
                while i<len(symbols):
                    if i+1<len(symbols) and (symbols[i],symbols[i+1])==best:
                        merged.append(symbols[i]+symbols[i+1]);i+=2
                    else:merged.append(symbols[i]);i+=1
                symbols=merged
            ids.extend(self.encoder[s] for s in symbols)
        ids.append(49407)
        if len(ids)>32:raise ValueError("CLIP context exceeds 32 tokens")
        return np.array([ids+[0]*(32-len(ids))],np.int64)

DTYPES={"tensor(int32)":np.int32,"tensor(int64)":np.int64,"tensor(uint8)":np.uint8,
        "tensor(float)":np.float32,"tensor(bool)":np.bool_}
def feed(session,values):
    result={}
    for node in session.get_inputs():
        if node.name not in values or node.type not in DTYPES:raise ValueError("Unknown ONNX input: "+node.name+" "+node.type)
        arr=np.asarray(values[node.name]);target=np.dtype(DTYPES[node.type])
        if arr.dtype!=target:
            if node.name not in ("tokens","original_height","original_width","box_labels","language_mask"):
                raise ValueError("Unexpected tensor dtype: "+node.name)
            arr=arr.astype(target)
        if arr.ndim!=len(node.shape) or any(isinstance(d,int) and d!=n for d,n in zip(node.shape,arr.shape)):
            raise ValueError("Unexpected tensor shape: "+node.name)
        result[node.name]=arr
    names=[n.name for n in session.get_outputs()]
    return dict(zip(names,session.run(names,result)))

def decode_masks(masks,scores,h,w,threshold=.5):
    masks=np.asarray(masks);scores=np.asarray(scores)
    if masks.ndim==4 and masks.shape[1]==1:masks=masks[:,0]
    if masks.ndim!=3 or masks.shape[1:]!=(h,w) or scores.shape!=(len(masks),):
        raise ValueError("Native mask dimensions or score shape mismatch")
    if masks.dtype.kind not in "bui" or not np.isin(masks,[0,1]).all():raise ValueError("Expected binary native output")
    if scores.dtype.kind!="f" or not np.isfinite(scores).all() or np.any((scores<0)|(scores>1)):
        raise ValueError("Invalid model scores")
    idx=np.where(scores>threshold)[0]
    idx=idx[np.argsort(-scores[idx],kind="stable")]
    if len(idx)>32:raise ValueError("More than 32 confident instances")
    return masks[idx].astype(bool),scores[idx]

class BrowserCPU:
    def __init__(self,root,threads=4):
        import onnxruntime as ort
        self.meta=json.loads((root/"pack.json").read_text())
        self.files=check_files(root,self.meta)
        self.tokenizer=ClipBPE(root/TOKENIZER)
        self.sessions={}
        for key,name in zip(("image","language","decoder"),GRAPH_SHA):
            options=ort.SessionOptions()
            options.intra_op_num_threads=threads;options.inter_op_num_threads=1
            s=ort.InferenceSession(str(root/name),sess_options=options,providers=["CPUExecutionProvider"])
            if s.get_providers()!=["CPUExecutionProvider"]:raise ValueError("Non-CPU runtime")
            self.sessions[key]=s
        self.signature={key:{"inputs":[{"name":n.name,"type":n.type,"shape":n.shape} for n in s.get_inputs()],
                             "outputs":[{"name":n.name,"type":n.type,"shape":n.shape} for n in s.get_outputs()]} for key,s in self.sessions.items()}
        if set(n.name for n in self.sessions["image"].get_inputs())!={"image"} or set(n.name for n in self.sessions["language"].get_inputs())!={"tokens"}:
            raise ValueError("Unexpected encoder signature")
        self.features=None
    def set_image(self,rgb):
        import cv2
        if rgb.dtype!=np.uint8 or rgb.ndim!=3 or rgb.shape[2]!=3 or rgb.shape[0]*rgb.shape[1]>2_000_000:
            raise ValueError("Invalid canonical RGB")
        self.h,self.w=rgb.shape[:2]
        x=np.ascontiguousarray(cv2.resize(rgb,(1008,1008),interpolation=cv2.INTER_LINEAR).transpose(2,0,1))
        self.features=feed(self.sessions["image"],{"image":x})
    def predict(self,text,box=None):
        if self.features is None:raise ValueError("Set canonical image first")
        lang=feed(self.sessions["language"],{"tokens":self.tokenizer.encode(text if box is None else "visual")})
        coords=[0.,0.,0.,0.]
        if box is not None:
            l,t,r,b=box
            if not 0<=l<r<=self.w or not 0<=t<b<=self.h:raise ValueError("Invalid exemplar")
            coords=[(l+r)/(2*self.w),(t+b)/(2*self.h),(r-l)/self.w,(b-t)/self.h]
        values={**self.features,"original_height":np.array(self.h,np.int64),"original_width":np.array(self.w,np.int64),
                "language_mask":lang["text_attention_mask"],"language_features":lang["text_memory"],
                "language_embeds":lang["text_embeds"],"box_coords":np.array(coords,np.float32).reshape(1,1,4),
                "box_labels":np.ones((1,1),np.int64),"box_masks":np.array([[box is None]],bool)}
        out=feed(self.sessions["decoder"],values)
        return decode_masks(out["masks"],out["scores"],self.h,self.w)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("directory",type=Path)
    a=p.parse_args();print(json.dumps(download(a.directory),indent=2))
if __name__=="__main__":main()
