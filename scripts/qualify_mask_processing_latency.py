"""Bounded synthetic operation latency; not physical GUI/soak admission."""
import argparse
import json
import platform
import statistics
import subprocess
import time
from pathlib import Path
import numpy as np
import cv2
import psutil
from backend.studio.mask_postprocessing import propose
from backend.studio.instance_separation import separate

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("report",type=Path)
    a=p.parse_args()
    cv2.setNumThreads(2)
    process=psutil.Process()
    report={"sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "platform":platform.platform(),"cpuCount":psutil.cpu_count(),"opencv":cv2.__version__,
            "scope":"SYNTHETIC_BACKEND_LATENCY_NOT_GUI_SLA","status":"FAIL","operations":[]}
    try:
        for h,w in ((960,960),(3000,4000)):
            mask=np.zeros((h,w),np.uint8)
            mask[h//5:4*h//5,w//5:4*w//5]=1
            mask[h//3:h//3+8,w//3:w//3+8]=0
            mask[1:h//8:16,1:w//8:16]=1
            original=mask.copy()
            for op,value in (("OPEN",15),("REMOVE_SMALL",4),("FILL_SMALL_HOLES",100)):
                times=[];rss=[]
                for _ in range(3):
                    start=time.perf_counter();changed,r=propose(mask,op,value)
                    times.append((time.perf_counter()-start)*1000);rss.append(process.memory_info().rss)
                    assert np.array_equal(mask,original) and changed.shape==mask.shape
                    assert r["before"]["area"]+r["addedPixels"]-r["removedPixels"]==r["after"]["area"]
                report["operations"].append({"operation":op,"size":[w,h],"samplesMs":times,"medianMs":statistics.median(times),"maxMs":max(times),"rssAfterMaxBytes":max(rss)})
        h,w=1000,2000
        mask=np.zeros((h,w),np.uint8);mask[100:900,100:1900]=1
        rgb=np.zeros((h,w,3),np.uint8);rgb[mask==1]=(100,180,60)
        times=[];rss=[]
        for _ in range(3):
            start=time.perf_counter();parts,r=separate(rgb,mask,((400,500),(1600,500)))
            times.append((time.perf_counter()-start)*1000);rss.append(process.memory_info().rss)
            assert np.array_equal(np.sum(parts,axis=0),mask) and r["overlapPixels"]==0
        report["operations"].append({"operation":"SEPARATE","size":[w,h],"samplesMs":times,"medianMs":statistics.median(times),"maxMs":max(times),"rssAfterMaxBytes":max(rss)})
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc);raise
    finally:
        a.report.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps(report,allow_nan=False),flush=True)

if __name__=="__main__":main()
