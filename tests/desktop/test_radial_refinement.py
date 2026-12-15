import io
import numpy as np
import pytest
from PIL import Image
from backend.studio.radial_refinement import refine_radial


def png(rgb):
    data=io.BytesIO()
    Image.fromarray(rgb).save(data,format="PNG")
    return data.getvalue()


def circle(radius):
    a=np.arange(16)*2*np.pi/16
    return np.c_[100+radius*np.cos(a),100+radius*np.sin(a)].tolist()


@pytest.mark.parametrize("radius",[42,65])
def test_radial_circle_inside_outside(radius):
    y,x=np.indices((200,200))
    rgb=np.full((200,200,3),[180,180,180],dtype=np.uint8)
    rgb[(x+.5-100)**2+(y+.5-100)**2<50**2]=[35,95,45]
    obj={"id":"p","categoryId":"c","points":circle(radius)}
    result=refine_radial(obj,png(rgb),200,200)
    assert result["moved"]==16 and not result["unsafe"]
    distances=np.linalg.norm(np.asarray(result["points"])-100,axis=1)
    assert np.max(np.abs(distances-50))<=2
    assert result["maxShift"]<=radius/2
    assert obj["points"]==circle(radius)


def test_flat_and_weak_contrast_unchanged():
    obj={"id":"p","categoryId":"c","points":circle(60)}
    rgb=np.full((200,200,3),120,dtype=np.uint8)
    rgb[50:150,50:150]=125
    result=refine_radial(obj,png(rgb),200,200)
    assert result["moved"]==0 and result["points"]==obj["points"]
    with pytest.raises(ValueError,match="RLE"):
        refine_radial(dict(obj,maskRle={}),png(rgb),200,200)


def test_no_transition_in_reach():
    obj={"id":"p","categoryId":"c","points":circle(30)}
    rgb=np.zeros((200,200,3),np.uint8)
    rgb[:,170:]=255
    result=refine_radial(obj,png(rgb),200,200)
    assert result["moved"]==0


@pytest.mark.parametrize("radius,direction,moved",[
    (65,"INWARD",16),(65,"OUTWARD",0),
    (42,"OUTWARD",16),(42,"INWARD",0),
    (65,"BOTH",16),(42,"BOTH",16)])
def test_direction_is_strict(radius,direction,moved):
    y,x=np.indices((200,200))
    rgb=np.full((200,200,3),[180,180,180],dtype=np.uint8)
    rgb[(x+.5-100)**2+(y+.5-100)**2<50**2]=[35,95,45]
    obj={"id":"p","categoryId":"c","points":circle(radius)}
    result=refine_radial(obj,png(rgb),200,200,direction=direction)
    assert result["direction"]==direction and result["moved"]==moved
    if not moved:
        assert result["points"]==obj["points"]
    else:
        distances=np.linalg.norm(np.asarray(result["points"])-100,axis=1)
        assert np.max(np.abs(distances-50))<=2
        if direction=="INWARD":
            assert np.all(distances<=radius+1e-8)
        if direction=="OUTWARD":
            assert np.all(distances>=radius-1e-8)


def test_invalid_direction():
    obj={"id":"p","categoryId":"c","points":circle(60)}
    with pytest.raises(ValueError,match="direction"):
        refine_radial(obj,png(np.zeros((200,200,3),np.uint8)),200,200,direction="REVERSE")
