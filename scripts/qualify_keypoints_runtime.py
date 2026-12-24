"""Local native R9 Canvas stress trial (synthetic; not release admission).

Run QT_QPA_PLATFORM=offscreen python scripts/qualify_keypoints_runtime.py.
A missed existing target returns nonzero; no CI gate change.
"""
import sys,time,math,itertools,json,argparse,platform
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint,QPointF,Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from desktop.app import Canvas
from backend.studio.cv2d_keypoints import CONTENT_VERSION,DEFINITION_VERSION,InstanceBinding,normalize_definition
from backend.studio.training_class_mapping import canonical,digest
def peak_rss_bytes():
    # Same native peak metric as the existing storage/desktop probes.
    if sys.platform=="win32":
        import psutil  # existing qualification-only dependency
        return psutil.Process().memory_info().peak_wset
    import resource
    value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform=="darwin" else value*1024


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case",choices=("slots","edges"),default="slots")
    args=parser.parse_args()
    points,instances=(512,8) if args.case=="slots" else (256,16)
    app=QApplication([])
    class Timed(Canvas):
        def __init__(self):super().__init__();self.times=[]
        def paintEvent(self,e):
            t=time.perf_counter();super().paintEvent(e);self.times.append((time.perf_counter()-t)*1000)
    c=Timed();c.resize(1440,900)
    w,h=10000,6000
    im=QImage(w,h,QImage.Format.Format_RGB32);im.fill(0xff243444)
    c._install_asset_image(im,[]);c.show();app.processEvents();c.repaint()
    before=peak_rss_bytes()
    schema=normalize_definition({"schemaVersion":DEFINITION_VERSION,"categoryCode":"001001001",
        "definitionId":"synthetic-stress","version":1,"minSupervised":1,"hflip":None,
        "slots":[{"id":f"p{i}","name":f"P{i}","required":False,"allowNA":True} for i in range(points)],
        "edges":[[f"p{a}",f"p{b}"] for a,b in itertools.islice(itertools.combinations(range(points),2),512)]})
    raw=canonical(schema);sha=digest(raw);base="a"*64
    rows=[{"instanceId":f"object-{i+1}","definitionSha256":sha,"regionRole":"BBOX_SUPPORT_ONLY",
           "points":[{"id":f"p{j}","state":"VISIBLE","xy":[0.,0.]} for j in range(points)]} for i in range(instances)]
    value={"schemaVersion":CONTENT_VERSION,"baseRevisionContentSha256":base,"instances":rows}
    context={"base_sha":base,"definitions":{sha:raw},"width":w,"height":h,
             "bindings":{row["instanceId"]:InstanceBinding("001001001",sha,"BBOX_SUPPORT_ONLY",(0.,0.,w,h)) for row in rows}}
    for i,row in enumerate(value["instances"]):
        for j,p in enumerate(row["points"]):
            n=i*points+j
            p.update(state="VISIBLE" if n%2 else "OCCLUDED_LABELED",xy=[100.+(n%100)*95.,100.+(n//100)*135.])
    objects=[{"id":r["instanceId"],"categoryId":"class-1","points":[[0.,0.],[float(w),0.],[float(w),float(h)],[0.,float(h)]]} for r in value["instances"]]
    c._install_asset_image(im,objects);c.install_keypoints(value,context);c.select_keypoint("object-1","p0")
    c.repaint();c.times.clear()
    for i in range(50):
        c.pan=QPointF((i%9)-4,(i%7)-3);c.repaint()
    pan=c.times[:];c.times.clear()
    c.reset_view();c.select_keypoint("object-1","p0")
    gestures=[]
    for i in range(20):
        start=c.keypoint_map_point(c._keypoint_slot("object-1","p0")["xy"]).toPoint()
        dest=start+QPoint(3 if i%2==0 else -3,2 if i%2==0 else -2)
        t=time.perf_counter()
        QTest.mousePress(c,Qt.MouseButton.LeftButton,pos=start);QTest.mouseMove(c,dest);QTest.mouseRelease(c,Qt.MouseButton.LeftButton,pos=dest)
        c.repaint()
        gestures.append((time.perf_counter()-t)*1000)
    def p95(s):return round(sorted(s)[math.ceil(.95*len(s))-1],3)
    result={"platform":platform.system(),"slots":points*instances,"edges":512*instances,"DPR":c.devicePixelRatioF(),"pan_p95_ms":p95(pan),"gesture_p95_ms":p95(gestures),"gesture_paint_p95_ms":p95(c.times),"history_length":len(c._undo),"display_cache_bytes":c._display_cache_bytes(),"history_bytes":sum(e[3] for e in c._undo),"incremental_peak_rss_mib":round((peak_rss_bytes()-before)/1024**2,2)}
    print(json.dumps(result,sort_keys=True),flush=True)
    c.close()
    sys.exit(0 if result["pan_p95_ms"]<=33 and result["gesture_paint_p95_ms"]<=33 and result["gesture_p95_ms"]<=100 and result["history_length"]==20 and result["history_bytes"]<=256*1024**2 and result["incremental_peak_rss_mib"]<=768 else 1)

if __name__=="__main__":main()
