"""Pure mlH915 contract tests; no AI/model dependencies."""
import random
import struct
import pytest
from backend.studio.mlh915 import (ACTIVE, PROFILES, decompose, restore, category_coco_id,
    rank_codes, validate_categories, mock_profile)

@pytest.mark.parametrize("profile",PROFILES)
def test_boundaries(profile):
    w=PROFILES[profile]
    maximum="9"*sum(w)
    minimum="1".zfill(w[0])+"0"*sum(w[1:])
    for code in (minimum,maximum):
        p=decompose(code,profile,preview=True)
        assert restore(p.decimal_id,profile,preview=True)==code
        assert p.path[-1]==code
        assert p.depth==(1 if code==minimum else len(w))
    if profile!=ACTIVE:
        with pytest.raises(ValueError,match="Reserved"):
            decompose(maximum,profile)

@pytest.mark.parametrize("bad",[None,2001003,True,"002001003 ","００２００１００３",
    "000001001","002000003","000000000","00200100","00200100A","002001003\n"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        decompose(bad)

def test_decomposition():
    p=decompose("002001003")
    assert p.segments==("002","001","003")
    assert p.path==("002000000","002001000","002001003")
    assert p.parent=="002001000" and p.depth==3 and p.decimal_id==2001003
    assert decompose("002000000").parent is None
    assert restore(2001003)=="002001003"
    for x in (True,1.0,"2001003",0,1000000000,2000003):
        with pytest.raises(ValueError):
            restore(x)

def test_profile_isolation_and_float():
    code="010101001"
    a=decompose(code)
    b=decompose(code,"H9_2223_V1",preview=True)
    assert a.decimal_id==b.decimal_id and a.segments!=b.segments
    assert struct.pack("f",999999998)==struct.pack("f",999999999)
    assert mock_profile("plants","plants-numeric-taxonomy") is None
    assert mock_profile("plants","industrial-mlh915-h9-333-taxonomy") is None
    with pytest.raises(ValueError,match="Unknown"):
        decompose(code,"unknown")

def test_rank_and_random_roundtrip():
    rng=random.Random(915)
    codes={f"{rng.randint(1,999):03}{rng.randint(1,999):03}{rng.randint(1,999):03}" for _ in range(10000)}
    assert len({decompose(c).decimal_id for c in codes})==len(codes)
    assert all(restore(decompose(c).decimal_id)==c for c in codes)
    chosen=["002001003","002001001","002002005"]
    expected={"002001001":0,"002001003":1,"002002005":2}
    for _ in range(100):
        rng.shuffle(chosen)
        assert rank_codes(chosen)==expected
    assert rank_codes(["002001003"])=={"002001003":0}
    for invalid in ([],["002001003","002001003"]):
        with pytest.raises(ValueError):
            rank_codes(invalid)

def test_eligibility_and_retirement():
    assert category_coco_id("002001003","INSTANCE",True)==2001003
    assert category_coco_id("002001003","BOTH",True)==2001003
    assert category_coco_id("002001003","MATERIAL",True) is None
    assert category_coco_id("002001000","INSTANCE",False) is None
    cats=[dict(categoryId="root",code="002000000",parentId=None,scope="INSTANCE",assignable=False,active=True,cocoId=None),
          dict(categoryId="g",code="002001000",parentId="root",scope="INSTANCE",assignable=False,active=True,cocoId=None),
          dict(categoryId="leaf",code="002001003",parentId="g",scope="INSTANCE",assignable=True,active=False,cocoId=2001003)]
    validate_categories(cats)
    for field,value in [("cocoId",3),("cocoId",2001003.0),("parentId","root"),("cocoId",None)]:
        changed=[dict(c) for c in cats];changed[-1][field]=value
        with pytest.raises(ValueError):
            validate_categories(changed)
