import numpy as np
import pytest
from backend.studio.video_onnx_cpu import Bank,Memory,pointer_position

def test_bank_bound_and_order():
    b=Bank();tokens=np.zeros((4096,1,64),np.float32);pos=tokens.copy()
    for i in range(25):b.append(Memory(i,tokens,pos,np.full(256,i,np.float32)))
    assert b.anchor.index==0 and [x.index for x in b.spatial]==list(range(19,25))
    assert len(b.pointers)==15
    tpos=np.repeat(np.arange(7,dtype=np.float32)[:,None],64,axis=1)
    out=b.inputs(25,30,tpos,np.zeros((64,256),np.float32),np.zeros(64,np.float32))
    assert out["spatial_memory"].shape==(7*4096,1,64)
    assert out["pointer_memory"].shape==(64,1,64)
    assert out["spatial_memory_position_embeddings"][0,0,0]==6
    assert out["spatial_memory_position_embeddings"][-1,0,0]==0
    assert out["pointer_memory"][4,0,0]==24
    with pytest.raises(ValueError):b.inputs(26,30,tpos,np.zeros((64,256),np.float32),np.zeros(64,np.float32))
    with pytest.raises(ValueError):b.append(Memory(26,tokens,pos,np.zeros(256,np.float32)))

def test_early_memory_no_padding():
    b=Bank();x=np.zeros((4096,1,64),np.float32);b.append(Memory(0,x,x,np.zeros(256,np.float32)))
    out=b.inputs(1,8,np.zeros((7,64),np.float32),np.zeros((64,256),np.float32),np.zeros(64,np.float32))
    assert out["spatial_memory"].shape==(4096,1,64)
    assert out["pointer_memory"].shape==(4,1,64)
    assert pointer_position(1,7,np.zeros((64,256),np.float32),np.ones(64,np.float32)).tolist()==[1.]*64
