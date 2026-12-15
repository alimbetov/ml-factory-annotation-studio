"""Actual four-graph CPU temporal smoke on deterministic moving shapes.
Optional independent real-video fixture directory with hash-pinned manifest.
No commercial or PyTorch parity admission.
"""
import argparse,hashlib,io,json,resource,subprocess,time
from pathlib import Path
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from backend.studio.segmentation import ImageIdentity,Prompts
from backend.studio.video_onnx_cpu import VideoEngine,ForwardSession
from scripts.ai_mask_metrics import evaluate

def sha(raw):return hashlib.sha256(raw).hexdigest()
def png(rgb):
    f=io.BytesIO();Image.fromarray(rgb).save(f,format="PNG");return f.getvalue()
def synthetic():
    rows=[]
    for i in range(8):
        gt=np.zeros((160,224),np.uint8);gt[35:90,25+5*i:85+5*i]=1
        gt2=np.zeros_like(gt);gt2[100:140,150-3*i:195-3*i]=1
        rgb=np.full((160,224,3),65,np.uint8);rgb[gt>0]=[230,155,35];rgb[gt2>0]=[30,175,220]
        rows.append((png(rgb),{"a":gt,"b":gt2},i*100000))
    seeds={"a":("class-1",Prompts(((50.,60.,1),(120.,20.,0)),(25.,35.,85.,90.))),
           "b":("class-2",Prompts(((170.,120.,1),(120.,20.,0)),(150.,100.,195.,140.)))}
    return rows,seeds,sha(b"".join(r[0] for r in rows))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("pack",type=Path);p.add_argument("parameters",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args()
    if a.report.exists():p.error("New report required")
    a.report.parent.mkdir(parents=True,exist_ok=True)
    report={"scope":"ACTUAL_SYNTHETIC_TEMPORAL_EXECUTION_NOT_REAL_VIDEO_OR_PARITY","sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "status":"FAIL","commercialAdmitted":False,"frames":[]}
    try:
        parameter_sha=sha(a.parameters.read_bytes());report["parameterSha256"]=parameter_sha
        start=time.perf_counter();engine=VideoEngine(a.pack,a.parameters,parameter_sha);report["loadMs"]=(time.perf_counter()-start)*1000
        rows,seeds,source=synthetic();session=ForwardSession(engine,source,len(rows),seeds)
        report.update(fingerprint=engine.fingerprint,sourceSha256=source)
        for i,(raw,gts,pts) in enumerate(rows):
            identity=ImageIdentity(str(i),sha(raw),0,224,160)
            start=time.perf_counter();result=session.predict_frame(source,pts,identity,raw)
            scores={}
            for track,gt in gts.items():
                prop=result[track]
                pred=cm.decode(prop.object()["maskRle"]) if prop else np.zeros_like(gt)
                scores[track]={"lost":prop is None,**evaluate(gt,pred)}
            row={"frame":i,"pts":pts,"elapsedMs":(time.perf_counter()-start)*1000,"tracks":scores}
            report["frames"].append(row);print(json.dumps(row,allow_nan=False),flush=True)
        report["executionComplete"]=len(report["frames"])==8
        report["allTracksRetained"]=not session.lost
        report["minimumIoU"]=min(t["iou"] for r in report["frames"] for t in r["tracks"].values())
        # Gate distinct from real video admission. Lost tracks cannot count as successful propagation.
        report["status"]="PASS" if report["executionComplete"] and report["allTracksRetained"] and report["minimumIoU"]>=.5 else "FAIL"
    except Exception as exc:report["error"]=str(exc)
    report["peakProcessRssBytes"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    a.report.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("RESULT",json.dumps(report,allow_nan=False),flush=True)
    return 0 if report["status"]=="PASS" else 1
if __name__=="__main__":raise SystemExit(main())
