import io,json,zipfile
import pytest
from PIL import Image
from backend.studio.preparation import Recipe,render
from backend.studio.service import Studio,ConflictError

def test_prepare_preview_commit_and_export(tmp_path):
    with Studio(tmp_path/"work") as studio:
        original=studio.get_image("demo-image")
        recipe=Recipe(rotation=90,crop=(10,20,100,200),brightness=1.1,contrast=1.2,gamma=.8,output=(256,256),fit="LETTERBOX")
        preview,size,meta=render(original,recipe)
        assert size==(256,256)
        assert render(original,recipe)[0]==preview
        with pytest.raises(ConflictError):
            studio.prepare_image("demo-image",0,recipe,preview_sha="bad")
        child=studio.prepare_image("demo-image",0,recipe,preview_sha=meta["outputSha256"])
        assert studio.get_image(child["id"])==preview
        assert studio.get_image("demo-image")==original
        assert child["groupId"]==studio.get_asset("demo-image")["groupId"]
        d=studio.save(child["id"],0,[{"id":"p","categoryId":"class-1","points":[[100,100],[140,100],[140,140]]}])
        studio.approve_mock(child["id"],d["revision"])
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            provenance=json.loads(z.read(f"provenance/{child['id']}.json"))
            assert provenance["preparation"]["outputSha256"]==meta["outputSha256"]
        with pytest.raises(ConflictError):
            studio.prepare_image(child["id"],0,recipe)

def test_crop_exact_and_invalid():
    image=Image.new("RGB",(10,20),"red")
    s=io.BytesIO();image.save(s,format="PNG")
    raw=s.getvalue()
    result,size,_=render(raw,Recipe(rotation=90,crop=(1,2,8,5)))
    assert size==(8,5)
    assert Image.open(io.BytesIO(result)).getpixel((0,0))==(255,0,0)
    for recipe in (Recipe(crop=(9,0,2,2)),Recipe(gamma=0),Recipe(output=(9000,10))):
        with pytest.raises(ValueError): render(raw,recipe)
