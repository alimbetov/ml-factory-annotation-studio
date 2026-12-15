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


def test_position_buffer_is_exact_previous_algorithm():
    rng=np.random.default_rng(21);b=Bank()
    for i in range(9):
        b.append(Memory(i,rng.normal(size=(4096,1,64)).astype(np.float32),
                        rng.normal(size=(4096,1,64)).astype(np.float32),rng.normal(size=256).astype(np.float32)))
    tpos=rng.normal(size=(7,64)).astype(np.float32)
    selected=[(b.anchor,6)]+[(m,9-m.index-1) for m in b.spatial]
    actual=b.inputs(9,12,tpos,np.zeros((64,256),np.float32),np.zeros(64,np.float32))
    assert np.array_equal(actual["spatial_memory"],np.concatenate([m.tokens for m,_ in selected]))
    assert np.array_equal(actual["spatial_memory_position_embeddings"],np.concatenate([m.pos+tpos[i].reshape(1,1,64) for m,i in selected]))

def test_loss_is_sticky_and_surviving_track_is_independent():
    import hashlib,io
    from PIL import Image
    from backend.studio.segmentation import ImageIdentity,Prompts,NoConsistentCandidate
    from backend.studio.video_onnx_cpu import ForwardSession
    raw=io.BytesIO();Image.new("RGB",(32,32)).save(raw,format="PNG");png=raw.getvalue()
    class Engine:
        fingerprint="a"*64
        def __init__(self):self.calls=[];self.encodes=0
        def encode(self,identity,data):self.encodes+=1;return None
        def step(self,identity,features,bank,index,frame_count,prompt):
            self.calls.append((id(bank),index))
            if index==1 and bank is session.banks["a"]:raise NoConsistentCandidate("occlusion")
            if index==2 and bank is session.banks["b"]:raise NoConsistentCandidate("occlusion")
            mask=np.zeros((32,32),np.uint8);mask[2:10,2:10]=1
            return mask,.9,1.
    e=Engine();session=ForwardSession(e,"b"*64,4,{"a":("damage",Prompts(((5.,5.,1),))),"b":("damage",Prompts(((5.,5.,1),)))})
    def run(i):
        identity=ImageIdentity(str(i),hashlib.sha256(png).hexdigest(),0,32,32)
        return session.predict_frame("b"*64,i,identity,png)
    assert all(run(0).values())
    second=run(1);assert second["a"] is None and second["b"] is not None
    assert run(2)=={"a":None,"b":None}
    assert run(3)=={"a":None,"b":None} and e.encodes==3
    assert [i for bank,i in e.calls if bank==id(session.banks["a"])]==[0,1]
    assert session.lost=={"a","b"}

def test_repeated_asset_and_bad_seed_fail_before_encode():
    from backend.studio.segmentation import ImageIdentity,Prompts
    from backend.studio.video_onnx_cpu import ForwardSession
    class Engine:
        fingerprint="a"*64
        def encode(self,*args):raise AssertionError("must not encode")
    with pytest.raises(ValueError,match="track identity"):ForwardSession(Engine(),"b"*64,2,{"":("damage",Prompts(((1.,1.,1),)))})
    session=ForwardSession(Engine(),"b"*64,2,{"a":("damage",Prompts(((100.,1.,1),)))})
    with pytest.raises(ValueError,match="point prompt"):session.predict_frame("b"*64,0,ImageIdentity("a","a"*64,0,32,32),b"")
    session.seen_assets.add("a")
    with pytest.raises(ValueError,match="repeated frame"):session.predict_frame("b"*64,0,ImageIdentity("a","a"*64,0,32,32),b"")
