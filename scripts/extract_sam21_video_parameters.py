"""Qualification only: extract missing learned arrays from hash-verified Meta weights."""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from backend.studio.sam_cpu import verify_checkpoint

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("checkpoint",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    if a.output.exists():p.error("New output required")
    import torch
    path=verify_checkpoint(a.checkpoint,"tiny")
    state=torch.load(path,map_location="cpu",weights_only=True)["model"]
    def array(key,shape):
        x=state[key].detach().float().numpy()
        if x.size!=int(np.prod(shape)) or not np.isfinite(x).all():raise ValueError("Invalid "+key)
        return x.reshape(shape)
    with a.output.open("xb") as f:
        np.savez(f,no_mem=array("no_mem_embed",(256,)),tpos=array("maskmem_tpos_enc",(7,64)),
                 pointer_weight=array("obj_ptr_tpos_proj.weight",(64,256)),pointer_bias=array("obj_ptr_tpos_proj.bias",(64,)))
    with a.output.open("rb") as f:print(hashlib.file_digest(f,"sha256").hexdigest())
if __name__=="__main__":main()
