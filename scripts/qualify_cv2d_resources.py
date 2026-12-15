"""Linux isolated resource observations, not interactive latency or release gate."""
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def measure(case):
    import numpy as np
    from backend.studio.cv2d_geometry import semantic_mask, oriented_box
    start=time.perf_counter()
    if case=="semantic_2048_200":
        objects=[dict(id=f"o{i}",categoryId="class-1",points=[
            [(i%20)*100,(i//20)*100],[(i%20)*100+10,(i//20)*100],
            [(i%20)*100+10,(i//20)*100+10],[(i%20)*100,(i//20)*100+10]]) for i in range(200)]
        mask,stats=semantic_mask(objects,2048,2048,{"class-1":1})
        assert stats["classPixels"]["class-1"]==20000
    elif case=="obb_5000":
        angle=np.arange(5000)*2*np.pi/5000
        points=np.column_stack((1024+800*np.cos(angle),1024+800*np.sin(angle))).tolist()
        box=oriented_box(dict(id="circle",categoryId="class-1",points=points),2048,2048)
        assert abs(box["area"]-1600**2)<10
    elif case=="semantic_dense_60mp_uint16":
        w,h=10000,6000
        objects=[dict(id="dense",categoryId="255",points=[[0,0],[w,0],[w,h],[0,h]])]
        mask,stats=semantic_mask(objects,w,h,{str(i):i for i in range(1,256)})
        assert mask.dtype==np.uint16 and stats["classPixels"]["255"]==w*h
    else:
        raise ValueError(case)
    print(json.dumps(dict(case=case,wallSeconds=round(time.perf_counter()-start,4),
                          peakRssKiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          scope="isolated Linux process including dependencies",status="PASS")))


if __name__=="__main__":
    if len(sys.argv)==2:
        measure(sys.argv[1])
    else:
        for case in ("semantic_2048_200","obb_5000","semantic_dense_60mp_uint16"):
            subprocess.run([sys.executable,__file__,case],check=True,timeout=120)
