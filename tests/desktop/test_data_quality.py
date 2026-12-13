import io
import numpy as np
import pytest
from PIL import Image
from backend.studio.data_quality import image_quality,dataset_statistics
from backend.studio.segmentation import ImageIdentity
from backend.studio.images import digest
from backend.studio.service import Studio


def test_quality_dark_and_sharp():
    def report(a):
        b=io.BytesIO();Image.fromarray(a).save(b,format="PNG");raw=b.getvalue()
        return image_quality(ImageIdentity("x",digest(raw),0,a.shape[1],a.shape[0]),raw)
    dark=report(np.zeros((64,64),dtype=np.uint8))
    assert dark["darkFraction"]==1 and dark["laplacianVariance"]==0
    checker=report((np.indices((64,64)).sum(axis=0)%2*255).astype(np.uint8))
    assert checker["darkFraction"]==checker["brightFraction"]==.5
    assert checker["laplacianVariance"]>dark["laplacianVariance"]


def test_stats_saved_geometry_and_no_mutation(tmp_path):
    with Studio(tmp_path/"work") as studio:
        studio.save("demo-image",0,[{"id":"small","categoryId":"class-1","points":[[1,1],[4,1],[4,4],[1,4]]},
                                    {"id":"large","categoryId":"class-2","points":[[10,10],[40,10],[40,40],[10,40]]}])
        before=studio.list_assets()
        result=dataset_statistics(before)
        assert result["objects"]==2 and result["smallObjectsByClass"]=={"class-1":1}
        assert result["classes"]=={"class-1":1,"class-2":1}
        assert studio.list_assets()==before
        def cancel():raise RuntimeError("cancel")
        with pytest.raises(RuntimeError,match="cancel"):
            dataset_statistics(before,checkpoint=cancel)
