"""Isolated kernel and actual offscreen Qt resource observations, not release admission."""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def measure(case):
    import resource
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


def measure_editor(output):
    """Actual Canvas paint and history under combined ceiling-size workload.

    The reported native process high-water minus pre-geometry current RSS
    is conservative (may include earlier transient allocations). Sampling
    only is not treated as a native peak. Offscreen is not physical UAT.
    """
    import math
    import os
    import platform
    import statistics
    import threading
    import copy
    import psutil
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from backend.studio.geometry import mask_from_array,validate_objects
    from desktop.app import Canvas

    class TimedCanvas(Canvas):
        def __init__(self):
            super().__init__()
            self.paint_ms=[]
        def paintEvent(self,event):
            begin=time.perf_counter()
            try:super().paintEvent(event)
            finally:self.paint_ms.append((time.perf_counter()-begin)*1000)

    app=QApplication.instance() or QApplication([])
    canvas=TimedCanvas()
    canvas.resize(1440,900)
    w,h=10000,6000
    image=QImage(w,h,QImage.Format.Format_RGB32)
    if image.isNull():raise RuntimeError("60 MP source image allocation failed")
    image.fill(0xff203040)
    canvas._install_asset_image(image,[])
    canvas.show()
    app.processEvents()
    canvas.repaint()
    process=psutil.Process()
    baseline=process.memory_info().rss
    observed=[baseline]
    stop=threading.Event()
    def sample():
        while not stop.wait(.005):
            observed[0]=max(observed[0],process.memory_info().rss)
    sampler=threading.Thread(target=sample,daemon=True)
    sampler.start()
    report={"scope":"actual offscreen Canvas; geometry-only; no AI engine",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "platform":platform.platform(),"cpu":platform.processor() or platform.machine(),
            "logicalCpu":os.cpu_count(),"hostRamBytes":psutil.virtual_memory().total,
            "viewport":[1440,900],"devicePixelRatio":canvas.devicePixelRatioF(),
            "width":w,"height":h,"objects":200,"maxPolygonVertices":5000,
            "historyTarget":50,"baselineRssBytes":baseline,"sampleIntervalMs":5}
    errors=[]
    try:
        objects=[dict(id=f"r{i}",categoryId="class-1",points=[
            [100+(i%20)*400,100+(i//20)*400],[200+(i%20)*400,100+(i//20)*400],
            [200+(i%20)*400,200+(i//20)*400],[100+(i%20)*400,200+(i//20)*400]])
            for i in range(198)]
        angle=np.arange(5000)*2*np.pi/5000
        objects.append(dict(id="complex",categoryId="class-1",
            points=np.column_stack((5000+1000*np.cos(angle),3000+1000*np.sin(angle))).tolist()))
        dense=np.ones((h,w),dtype=np.uint8)
        dense[::128,:]=0
        rle=mask_from_array(dense,w,h)
        del dense
        objects.append(dict(id="dense",categoryId="class-1",geometryType="MASK",maskRle=rle))
        report["denseRleEncodedBytes"]=len(rle["counts"])
        objects=validate_objects(objects,w,h)
        canvas._commit_draft(objects)
        canvas.set_tool("MOVE")
        canvas.set_overlay("POLYGON",0)
        # Fifty actual mutation/undo entries. 50-entry limit includes the
        # initial geometry publication, so one oldest entry may age out.
        input_ms=[]
        canvas.paint_ms.clear()
        for i in range(50):
            begin=time.perf_counter()
            point=copy.deepcopy(canvas.objects[0]["points"][0])
            point[0]+=1 if i%2==0 else -1
            canvas.move_vertex(0,point)
            canvas.repaint()
            app.processEvents()
            input_ms.append((time.perf_counter()-begin)*1000)
        report["historyEntries"]=len(canvas._undo)
        report["historySerializedBytes"]=sum(x[3] for x in canvas._undo+canvas._redo)
        if report["historyEntries"]!=50 or report["historySerializedBytes"]>canvas.HISTORY_BYTE_LIMIT:
            errors.append("HISTORY_BUDGET")
        before=copy.deepcopy(canvas.objects)
        for _ in range(5):
            canvas.undo()
            canvas.redo()
        if canvas.objects!=before:errors.append("HISTORY_ROUNDTRIP")
        canvas.set_overlay("POLYGON",198)
        for _ in range(20):canvas.repaint();app.processEvents()
        canvas.set_overlay("MASK",199)
        for _ in range(20):canvas.repaint();app.processEvents()
        try:canvas.set_overlay("ALL_MASKS",199)
        except ValueError:report["oversizedAllMasksRejected"]=True
        else:errors.append("OVERLAY_WORK_LIMIT")
        def p95(values):return sorted(values)[max(0,math.ceil(.95*len(values))-1)]
        report["paintSamples"]=len(canvas.paint_ms)
        report["paintP95Ms"]=p95(canvas.paint_ms)
        report["inputMutationSamples"]=len(input_ms)
        report["inputMutationToPaintP95Ms"]=p95(input_ms)
        report["inputTimingScope"]="direct actual Canvas mutation + synchronous repaint, not physical event-to-display"
        if report["paintP95Ms"]>33:errors.append("PAINT_P95")
        if report["inputMutationToPaintP95Ms"]>100:errors.append("INPUT_MUTATION_P95")
    except Exception as exc:
        errors.append(type(exc).__name__+": "+str(exc))
    finally:
        stop.set();sampler.join()
        info=process.memory_info()
        if sys.platform=="win32":
            native_peak=getattr(info,"peak_wset",None)
        else:
            import resource
            native_peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=="darwin" else 1024)
        report["sampledPeakRssBytes"]=max(observed[0],info.rss)
        report["nativePeakRssBytes"]=native_peak
        report["incrementalNativePeakBytes"]=max(0,native_peak-baseline) if native_peak is not None else None
        if native_peak is None:errors.append("NATIVE_PEAK_UNAVAILABLE")
        elif native_peak-baseline>768*1024**2:errors.append("GEOMETRY_RSS")
        report["violations"]=errors
        report["referenceRamMet"]=report["hostRamBytes"]>=16*1024**3
        report["status"]="FAIL" if errors else "OBSERVATION_WITHIN_LIMITS"
        report["qualificationStatus"]="OPEN"  # physical input/display and reference host/protocol not attested
        Path(output).parent.mkdir(parents=True,exist_ok=True)
        Path(output).write_text(json.dumps(report,indent=2),encoding="utf-8")
        canvas.close()
    print(json.dumps(report))
    if errors:raise RuntimeError("Actual geometry resource probe: "+", ".join(errors))


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--editor":
        measure_editor(sys.argv[2])
    elif len(sys.argv)==2:
        measure(sys.argv[1])
    else:
        for case in ("semantic_2048_200","obb_5000","semantic_dense_60mp_uint16"):
            subprocess.run([sys.executable,__file__,case],check=True,timeout=120)
