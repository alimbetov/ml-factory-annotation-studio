import io,json,zipfile
import pytest
from backend.studio.service import Studio
from backend.studio.geometry import GeometryError

def test_append_only_catalog_export(tmp_path):
    work=tmp_path/"work"
    with Studio(work) as studio:
        rows=studio.add_category("Leaf","plant")
        assert rows[-1]["coco_id"]==3
        with pytest.raises(ValueError): studio.add_category("leaf","plant")
        obj={"id":"p","categoryId":"class-3","points":[[10,10],[50,10],[50,50]]}
        result=studio.save("demo-image",0,[obj])
        studio.approve_mock("demo-image",result["revision"])
        with zipfile.ZipFile(io.BytesIO(studio.export_bytes())) as z:
            coco=json.loads(z.read("instances.json"))
            assert coco["annotations"][0]["category_id"]==3
            assert coco["categories"][-1]=={"id":3,"name":"Leaf","supercategory":"plant"}
            assert json.loads(z.read("manifest.json"))["taxonomyVersion"]=="mock-v2"
    with Studio(work) as studio:
        assert studio.taxonomy()[-1]["name"]=="Leaf"
        assert studio.get_asset("demo-image")["objects"][0]["categoryId"]=="class-3"
    with Studio(tmp_path/"other") as studio:
        assert len(studio.taxonomy())==2
        with pytest.raises(GeometryError): studio.save("demo-image",0,[obj])
