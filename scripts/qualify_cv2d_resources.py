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
    import threading
    import copy
    import psutil
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtGui import QImage
    from backend.studio.geometry import mask_from_array,validate_objects
    from desktop.app import Canvas

    class TimedCanvas(Canvas):
        def __init__(self):
            super().__init__()
            self.paint_ms=[]
            self.history_size_ms=[]
            self.history_snapshot_ms=[]
            self.mutation_ms=[]
        def _history_size(self,state,**kwargs):
            begin=time.perf_counter()
            try:return super()._history_size(state,**kwargs)
            finally:self.history_size_ms.append((time.perf_counter()-begin)*1000)
        def _history_snapshot(self,size,**kwargs):
            begin=time.perf_counter()
            try:return super()._history_snapshot(size,**kwargs)
            finally:self.history_snapshot_ms.append((time.perf_counter()-begin)*1000)
        def _commit_draft(self,*args,**kwargs):
            begin=time.perf_counter()
            try:return super()._commit_draft(*args,**kwargs)
            finally:self.mutation_ms.append((time.perf_counter()-begin)*1000)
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
    report={"scope":"actual Qt Canvas; geometry-only; no AI engine","qtPlatform":app.platformName(),
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "platform":platform.platform(),"cpu":platform.processor() or platform.machine(),
            "logicalCpu":os.cpu_count(),"hostRamBytes":psutil.virtual_memory().total,
            "requestedViewport":[1440,900],"viewport":[canvas.width(),canvas.height()],"devicePixelRatio":canvas.devicePixelRatioF(),
            "width":w,"height":h,"objects":200,"maxPolygonVertices":5000,
            "historyTarget":50,"baselineRssBytes":baseline,"sampleIntervalMs":5}
    errors=[]
    def p95(values):
        if not values:
            raise RuntimeError('Missing timing samples')
        return sorted(values)[math.ceil(.95*len(values))-1]
    def paint_phase(name, start):
        values=canvas.paint_ms[start:]
        report.setdefault('paintPhases',{})[name]={'samples':len(values),'p95Ms':p95(values)}
        if report['paintPhases'][name]['p95Ms']>33:
            errors.append('PAINT_P95_'+name.upper())
    try:
        objects=[dict(id=f"r{i}",categoryId="class-1",points=[
            [100+(i%20)*400,100+(i//20)*400],[200+(i%20)*400,100+(i//20)*400],
            [200+(i%20)*400,200+(i//20)*400],[100+(i%20)*400,200+(i//20)*400]])
            for i in range(198)]
        # Two existing slots are large enough for unambiguous screen-space
        # shape handles at the 60 MP fit scale; total object count stays 200.
        objects[196]["points"]=[[1000,4500],[1800,4500],[1800,5000],[1000,5000]]
        objects[197]["points"]=[[2400,4500],[3200,4500],[3200,5000],[2400,5000]]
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
        canvas.professional_box=True
        canvas.obb_enabled=True
        canvas.intent_enabled=True
        shape_claims={"r196":{"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"},
                      "r197":{"intent":"ORIENTED_BOUND","sourceTool":"OBB"}}
        canvas._commit_draft(objects,intent_updates=shape_claims)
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
        paint_phase('direct_mutation',0)
        report["historyEntries"]=len(canvas._undo)
        report["historySerializedBytes"]=sum(x[3] for x in canvas._undo+canvas._redo)
        if report["historyEntries"]!=50 or report["historySerializedBytes"]>canvas.HISTORY_BYTE_LIMIT:
            errors.append("HISTORY_BUDGET")
        before=copy.deepcopy(canvas.objects)
        for _ in range(5):
            canvas.undo()
            canvas.redo()
        if canvas.objects!=before:errors.append("HISTORY_ROUNDTRIP")
        # Exercise the real Qt press/move/release path, not just move_vertex.
        # Offscreen event-to-repaint is not physical input-to-display.
        canvas.set_overlay("POLYGON",0)
        canvas.list_polygon_edit=True
        app.processEvents()
        event_errors=[]
        canvas.editBlocked.connect(event_errors.append)
        canvas.editFailed=lambda exc:event_errors.append(str(exc))
        origin=canvas.map_point(canvas.objects[0]["points"][0]).toPoint()
        target=origin+QPoint(4,0)
        press_ms=[]
        preview_ms=[]
        release_ms=[]
        start_paint=len(canvas.paint_ms)
        for i in range(50):
            previous=canvas.objects
            start=canvas.map_point(previous[0]["points"][0]).toPoint()
            end=target if i%2==0 else origin
            n=len(canvas.paint_ms)
            begin=time.perf_counter()
            QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start,delay=0)
            app.processEvents()
            if len(canvas.paint_ms)==n:canvas.repaint()
            press_ms.append((time.perf_counter()-begin)*1000)
            if canvas._vertex_drag is None or canvas.vertex_index!=0:
                raise RuntimeError("QT_VERTEX_CAPTURE_MISSING")
            n=len(canvas.paint_ms)
            begin=time.perf_counter()
            QTest.mouseMove(canvas,end,delay=0)
            app.processEvents()
            if len(canvas.paint_ms)==n:
                canvas.repaint()
            preview_ms.append((time.perf_counter()-begin)*1000)
            if len(canvas.paint_ms)==n or canvas._drag_preview is None or canvas.objects!=previous:
                raise RuntimeError("QT_VERTEX_PREVIEW_INVALID")
            n=len(canvas.paint_ms)
            begin=time.perf_counter()
            QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end,delay=0)
            app.processEvents()
            if len(canvas.paint_ms)==n:
                canvas.repaint()
            release_ms.append((time.perf_counter()-begin)*1000)
            if (len(canvas.paint_ms)==n or canvas.pointer_capture_active()
                    or canvas.objects==previous or canvas.objects[1:]!=previous[1:]
                    or canvas.map_point(canvas.objects[0]["points"][0]).toPoint()!=end):
                raise RuntimeError("QT_VERTEX_COMMIT_INVALID")
        if event_errors:errors.append("QT_EDIT_ERRORS: "+str(event_errors))
        report["qtPressSamples"]=len(press_ms)
        report["qtPressToPaintP95Ms"]=p95(press_ms)
        if p95(press_ms)>100:errors.append("QT_PRESS_P95")
        report["qtPreviewSamples"]=len(preview_ms)
        report["qtReleaseSamples"]=len(release_ms)
        report["qtPreviewToPaintP95Ms"]=p95(preview_ms)
        report["qtReleaseToPaintP95Ms"]=p95(release_ms)
        report["qtTimingScope"]="QTest event dispatch through Qt Canvas to completed paint; not physical display"
        if report["qtPreviewToPaintP95Ms"]>100:errors.append("QT_PREVIEW_P95")
        if report["qtReleaseToPaintP95Ms"]>100:errors.append("QT_RELEASE_P95")
        paint_phase('qt_vertex_drag',start_paint)
        report["historyEntriesAfterQt"]=len(canvas._undo)
        report["historySerializedBytesAfterQt"]=sum(x[3] for x in canvas._undo+canvas._redo)
        if (report["historyEntriesAfterQt"]!=50
                or report["historySerializedBytesAfterQt"]>canvas.HISTORY_BYTE_LIMIT):
            errors.append("QT_HISTORY_BUDGET")
        # Real shape moves at the same combined workload, preserving their
        # provenance. This is still Canvas/offscreen, not full-window UAT.
        for mode,index in (("BOX",196),("OBB",197)):
            canvas.set_tool(mode)
            canvas.set_overlay("POLYGON",index)
            app.processEvents()
            start_paint=len(canvas.paint_ms)
            press=[];preview=[];release=[]
            for i in range(20):
                previous=canvas.objects
                original_points=copy.deepcopy(previous[index]["points"])
                cx=sum(p[0] for p in original_points)/4
                cy=sum(p[1] for p in original_points)/4
                origin=canvas.map_point((cx,cy)).toPoint()
                target=origin+QPoint(4 if i%2==0 else -4,0)
                n=len(canvas.paint_ms)
                begin=time.perf_counter()
                QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=origin,delay=0)
                app.processEvents()
                if len(canvas.paint_ms)==n:canvas.repaint()
                press.append((time.perf_counter()-begin)*1000)
                if canvas._box_gesture is None or canvas._box_gesture["handle"]!="MOVE":
                    raise RuntimeError(mode+"_CAPTURE_MISSING")
                n=len(canvas.paint_ms)
                begin=time.perf_counter()
                QTest.mouseMove(canvas,target,delay=0)
                app.processEvents()
                if len(canvas.paint_ms)==n:canvas.repaint()
                preview.append((time.perf_counter()-begin)*1000)
                if canvas._box_preview is None or canvas.objects[index]["points"]!=original_points:
                    raise RuntimeError(mode+"_PREVIEW_INVALID")
                n=len(canvas.paint_ms)
                begin=time.perf_counter()
                QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=target,delay=0)
                app.processEvents()
                if len(canvas.paint_ms)==n:canvas.repaint()
                release.append((time.perf_counter()-begin)*1000)
                if (canvas.pointer_capture_active() or canvas.objects[index]["points"]==original_points
                        or canvas.objects[:index]!=previous[:index] or canvas.objects[index+1:]!=previous[index+1:]
                        or canvas.geometry_intent.get(previous[index]["id"])!=shape_claims[previous[index]["id"]]):
                    raise RuntimeError(mode+"_COMMIT_INVALID")
            report.setdefault("shapeGesturePhases",{})[mode]={
                "pressSamples":len(press),"previewSamples":len(preview),"releaseSamples":len(release),
                "pressP95Ms":p95(press),"previewP95Ms":p95(preview),"releaseP95Ms":p95(release)}
            if max(p95(press),p95(preview),p95(release))>100:errors.append(mode+"_INPUT_P95")
            paint_phase("qt_"+mode.lower()+"_move",start_paint)
        if event_errors:errors.append("QT_SHAPE_EDIT_ERRORS: "+str(event_errors))
        report["historyEntriesAfterShapes"]=len(canvas._undo)
        report["historyBytesAfterShapes"]=sum(x[3] for x in canvas._undo+canvas._redo)
        if (report["historyEntriesAfterShapes"]!=50
                or report["historyBytesAfterShapes"]>canvas.HISTORY_BYTE_LIMIT):
            errors.append("SHAPE_HISTORY_BUDGET")
        canvas.set_tool("MOVE")
        canvas.set_overlay("POLYGON",198)
        canvas.list_polygon_edit=True
        start_paint=len(canvas.paint_ms)
        for _ in range(20):canvas.repaint();app.processEvents()
        paint_phase('complex_polygon',start_paint)
        canvas.set_overlay("MASK",199)
        start_paint=len(canvas.paint_ms)
        for _ in range(20):canvas.repaint();app.processEvents()
        paint_phase('dense_mask',start_paint)
        try:canvas.set_overlay("ALL_MASKS",199)
        except ValueError:report["oversizedAllMasksRejected"]=True
        else:errors.append("OVERLAY_WORK_LIMIT")
        report["mutationProfile"]={name:{"samples":len(values),"p95Ms":p95(values)}
            for name,values in (("historySize",canvas.history_size_ms),
                                ("historySnapshot",canvas.history_snapshot_ms),
                                ("commitDraft",canvas.mutation_ms)) if values}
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
