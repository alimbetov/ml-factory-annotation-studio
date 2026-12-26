"""Reproducible Qt visual capture and bounded/extended MOCK workspace exercise.

Real widgets and SQLite; synthetic photos and optional actual CPU inference.
A successful run is engineering evidence only, never physical human UAT.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import time

import psutil
from PIL import Image, ImageDraw
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QApplication, QLabel, QAbstractButton, QComboBox

from backend.studio.mock_catalog import MockCatalog, MockSession, workspace_for
from backend.studio.project_taxonomy import fixture_snapshot
from backend.studio.service import Studio
from desktop.client_shell import ClientWindow


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(asset, png):
    return {"revision":asset["revision"],"status":asset["status"],
            "imageSha256":digest(png),
            "objectsSha256":digest(json.dumps(asset["objects"],sort_keys=True,separators=(",",":")).encode())}


def memory():
    process=psutil.Process()
    parent=process.memory_info().rss
    child=0
    count=0
    for item in process.children(recursive=True):
        try:
            child+=item.memory_info().rss
            count+=1
        except psutil.NoSuchProcess:
            continue
    return {"parentRss":parent,"childRss":child,"totalRss":parent+child,"childCount":count}


def qt_rect(widget):
    return [widget.width(),widget.height()]


def capture(window, output, app):
    rows=[]
    for width,height in ((1280,800),(1440,900),(1920,1080),(2560,1440)):
        for theme in ("dark","light"):
            window.theme_choice.setCurrentIndex(window.theme_choice.findData(theme))
            for focus in (False,True):
                window.focus_btn.setChecked(focus)
                window.resize(width,height)
                app.processEvents()
                QTest.qWait(30)
                actual=qt_rect(window)
                canvas=qt_rect(window.canvas)
                client=qt_rect(window.editor_page)
                ratio=canvas[0]*canvas[1]/max(1,client[0]*client[1])
                pixmap=window.grab()
                name=f"{width}x{height}-{theme}-{'focus' if focus else 'normal'}.png"
                require(pixmap.save(str(output/name),"PNG"),"Screenshot write failed")
                controls=[window.save_btn,window.finish,window.ai_accept,window.ai_run,
                          window.ai_reject,window.undo_btn,window.redo_btn,window.focus_btn,
                          window.category,window.ai_model,window.ai_smart_click,window.overlay,
                          window.zoom_in_btn,window.zoom_out_btn,window.fit_view_btn,
                          window.show_overlays,window.mask_strength,window.coco_preview_btn,
                          window.status,*window.tool_buttons.values(),window.midpoints_btn,
                          window.contour_ai_btn,window.contour_contrast_btn]
                if not focus:
                    controls.extend((window.materials_btn,window.inspector_btn,
                                     window.keypoints_toggle,window.mock_augmentation_btn))
                clipped=[]
                rail=window.tool_rail_scroll
                scroll_position=rail.verticalScrollBar().value() if rail is not None else None
                for widget in controls:
                    # A scrolling tool rail is intentional; each individual
                    # control must fit inside the viewport when scrolled to it.
                    in_rail=rail is not None and window.tool_rail.isAncestorOf(widget)
                    if in_rail:
                        rail.ensureWidgetVisible(widget,0,0)
                        viewport=rail.viewport()
                        if not (viewport.rect().contains(widget.mapTo(viewport,widget.rect().topLeft()))
                                and viewport.rect().contains(widget.mapTo(viewport,widget.rect().bottomRight()))):
                            clipped.append(widget.accessibleName() or widget.objectName())
                    top=widget.mapTo(window,widget.rect().topLeft())
                    bottom=widget.mapTo(window,widget.rect().bottomRight())
                    if not widget.isVisible() or not window.rect().contains(top) or not window.rect().contains(bottom):
                        clipped.append(widget.accessibleName() or widget.objectName() or type(widget).__name__)
                if rail is not None:
                    rail.verticalScrollBar().setValue(scroll_position)
                target=.90 if focus else .60
                missing=[]
                for widget in [w for kind in (QLabel,QAbstractButton,QComboBox) for w in window.findChildren(kind)]:
                    if not widget.isVisible(): continue
                    label=widget.currentText() if isinstance(widget,QComboBox) else widget.text()
                    metrics=QFontMetrics(widget.font())
                    for ch in sorted(set(label)):
                        if ch.isprintable() and not ch.isspace() and not metrics.inFontUcs4(ord(ch)):
                            missing.append({"widget":widget.objectName() or type(widget).__name__,"codepoint":f"U+{ord(ch):04X}"})
                rows.append({"requested": [width,height],"actual":actual,"theme":theme,"focus":focus,
                             "canvas":canvas,"editorClient":client,"canvasRatio":round(ratio,4),
                             "targetRatio":target,"dpr":pixmap.devicePixelRatio(),"screenshot":name,
                             "clippedControls":clipped,"exactWindowSize":actual==[width,height],
                             "missingGlyphs":missing,"criteriaMet":actual==[width,height] and ratio>=target and not clipped and not missing})
    window.focus_btn.setChecked(False)
    return rows


def click_point(window, point):
    pos=window.canvas.map_point(point).toPoint()
    require(window.canvas.rect().contains(pos),"Requested point outside canvas")
    QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=pos)


def annotate(window):
    """Exercise real UI: first polygon or existing object's class edit, then save."""
    if not window.canvas.objects:
        window.select_tool("DRAW")
        for point in ((80,80),(200,80),(200,200),(80,200)):
            click_point(window,point)
        require(window.finish.isEnabled(),"Polygon completion blocked")
        window.finish.click()
    else:
        window.object_list.setCurrentRow(0)
        current=window.canvas.objects[0]["categoryId"]
        category="PL-DAMAGE" if current=="PL-HEALTHY" else "PL-HEALTHY"
        window.category.setCurrentIndex(window.category.findData(category))
        window.reclassify_object()
    require(window.dirty and window.save_btn.isEnabled(),"Edit did not enable save")
    revision=window.asset["revision"]
    window.save_btn.click()
    require(window.asset["revision"]==revision+1 and not window.dirty,"Saved revision not observed")


def ai_preview(window,app,model):
    window.ai_model.setCurrentIndex(window.ai_model.findData(model))
    window.ai_smart_click.setChecked(True)
    window.select_tool("AI_POS")
    click_point(window,(128,128))
    require(window._ai_timer.isActive(),"Smart Click was not scheduled")
    deadline=time.monotonic()+400
    while (window._ai_timer.isActive() or window._job is not None) and time.monotonic()<deadline:
        QTest.qWait(25)
    require(not window._ai_timer.isActive() and window._job is None,"AI worker timeout")
    require(window.ai_proposal is not None,"No AI proposal")
    window.ai_reject.click()
    require(window.ai_proposal is None and not window.dirty,"Preview rejection changed draft")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="New evidence directory; never a real workspace")
    parser.add_argument("--assets",type=int,default=4)
    parser.add_argument("--cycles",type=int,default=12)
    parser.add_argument("--duration-seconds",type=float,default=0)
    parser.add_argument("--interval-seconds",type=float,default=0)
    parser.add_argument("--rss-growth-mib",type=float,default=256)
    parser.add_argument("--model",choices=("tiny","small","sam21-tiny-onnx-fp32","sam21-small-onnx-fp32","efficientsam-fp32","efficientsam-int8","grabcut"))
    parser.add_argument("--visual-only",action="store_true")
    args=parser.parse_args()
    if not 1<=args.assets<=500 or not 1<=args.cycles<=100000 or not 0<=args.duration_seconds<=86400 or not 0<=args.interval_seconds<=600 or not 0<args.rss_growth_mib<=16384:
        parser.error("Invalid qualification workload or RSS budget")
    output=args.output.expanduser().resolve()
    output.mkdir(parents=True,exist_ok=False)
    (output/"screenshots").mkdir()
    # Never modify the operator's preferences or existing project data.
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,str(output/"settings"))
    app=QApplication.instance() or QApplication([])
    # Windows offscreen may not discover installed system fonts automatically.
    # Load existing OS font locally; no font binaries distributed by the project.
    if platform.system()=="Windows" and app.platformName()=="offscreen":
        for name in ("segoeui.ttf","segoeuib.ttf","arial.ttf"):
            path=Path(os.environ.get("WINDIR",r"C:\Windows"))/"Fonts"/name
            if path.is_file(): QFontDatabase.addApplicationFont(str(path))
    report={"status":"FAILED","scope":"ENGINEERING_QT_MOCK_NOT_PHYSICAL_UAT",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "trackedChanges":subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).splitlines(),
            "platform":platform.platform(),"qtPlatform":app.platformName(),"requestedAssets":args.assets,
            "requestedCycles":args.cycles,"requestedDurationSeconds":args.duration_seconds,
            "model":args.model,"rssGrowthBudgetMiB":args.rss_growth_mib,
            "visual":[],"completedCycles":0,"aiRequests":0}
    authority=MockCatalog(output/"authority")
    session=MockSession("annotator-a","plants")
    workspace=workspace_for(authority.root,session)
    studio=Studio(workspace)
    window=None
    errors=[]
    expected={}
    samples=[]
    latencies=[]
    try:
        window=ClientWindow(studio,session,authority)
        window.show_error=lambda exc:errors.append(str(exc))
        window.canvas.editFailed=window.show_error
        descriptor,raw=fixture_snapshot(session)
        window._accept_taxonomy(descriptor,window.taxonomy_cache.store(descriptor,raw))
        identifiers=[]
        for i in range(args.assets):
            source=output/f"fixture-{i:03}.png"
            image=Image.new("RGB",(512,512),(40,65,45))
            draw=ImageDraw.Draw(image)
            draw.ellipse((60,60,360,380),fill=(135,170,85))
            draw.ellipse((100,100,160+i%30,175),fill=(150,95,50))
            image.save(source)
            asset=studio.import_file(source)
            studio.bind_project_taxonomy(window.taxonomy_cache,descriptor,asset["id"],["PL-LEAF"])
            identifiers.append(asset["id"])
        window.load_asset(identifiers[0])
        window.open_page(window.editor_page)
        window.resize(1440,900)
        window.show()
        window.activateWindow()
        app.processEvents()
        window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
        annotate(window)
        require(not errors,str(errors))
        expected[identifiers[0]]=fingerprint(window.asset,studio.get_image(identifiers[0]))
        report["visual"]=capture(window,output/"screenshots",app)
        report["visualCriteriaMet"]=all(row["criteriaMet"] for row in report["visual"])
        metrics=QFontMetrics(window.save_btn.font())
        report["fontEvidence"]={"family":window.save_btn.font().family(),"cyrillicGlyphs":all(metrics.inFontUcs4(ord(ch)) for ch in "Сохранить")}
        print(json.dumps({"visualRows":report["visual"],"fontEvidence":report["fontEvidence"]},ensure_ascii=True),flush=True)
        # Layout measurements are distinct from functional correctness. Do not
        # declare visual acceptance when a target fails; retain screenshots.
        if not args.visual_only:
            window.resize(1440,900)
            start=time.monotonic()
            cycle=0
            warmup=min(4,args.cycles)
            with (output/"cycles.jsonl").open("x",encoding="utf-8",buffering=1) as events:
                while cycle<args.cycles or time.monotonic()-start<args.duration_seconds:
                    begin=time.monotonic()
                    identifier=identifiers[cycle%len(identifiers)]
                    window.load_asset(identifier)
                    window.theme_choice.setCurrentIndex(cycle%2)
                    window.focus_btn.setChecked(cycle%2==0)
                    window.show_overlays.setChecked(True)
                    window.mask_strength.setValue(50+cycle%51)
                    window.canvas.reset_view()
                    app.processEvents()
                    if identifier in expected:
                        require(fingerprint(window.asset,studio.get_image(identifier))==expected[identifier],"Stored revision mismatch before editing")
                    window.category.setCurrentIndex(window.category.findData("PL-HEALTHY"))
                    if args.model:
                        ai_preview(window,app,args.model)
                        report["aiRequests"]+=1
                    annotate(window)
                    require(not errors,str(errors))
                    expected[identifier]=fingerprint(window.asset,studio.get_image(identifier))
                    app.processEvents()
                    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
                    sample=memory()
                    elapsed=time.monotonic()-begin
                    latencies.append(elapsed)
                    samples.append(sample)
                    cycle+=1
                    report["completedCycles"]=cycle
                    events.write(json.dumps({"cycle":cycle,"asset":identifier,"elapsedSeconds":elapsed,
                                             "memory":sample,"saved":expected[identifier]})+"\n")
                    events.flush()
                    if args.interval_seconds:
                        until=time.monotonic()+args.interval_seconds
                        while time.monotonic()<until:
                            QTest.qWait(max(1,min(1000,int((until-time.monotonic())*1000))))
            report["elapsedSeconds"]=time.monotonic()-start
            totals=[item["totalRss"] for item in samples]
            baseline=statistics.median(totals[:warmup])
            growth=max(totals[warmup:] or totals[-1:])-baseline
            report["memory"]={"first":samples[0],"last":samples[-1],"peakSampledRss":max(totals),
                              "warmupCycles":warmup,"warmupMedianRss":baseline,
                              "postWarmupPeakGrowthMiB":growth/(1024*1024)}
            ordered=sorted(latencies)
            report["cycleSeconds"]={"p50":statistics.median(ordered),"p95":ordered[max(0,(95*len(ordered)+99)//100-1)]}
            report["memoryBudgetMet"]=growth<=args.rss_growth_mib*1024*1024
        window.close()
        window.deleteLater()
        window=None
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        app.processEvents()
        with Studio(workspace) as reopened:
            for identifier,value in expected.items():
                require(fingerprint(reopened.get_asset(identifier),reopened.get_image(identifier))==value,"Reopen integrity mismatch")
        report["reopenedVerifiedAssets"]=len(expected)
        require(report.get("memoryBudgetMet",True),"Sampled RSS growth exceeded configured budget")
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc)
        raise
    finally:
        if window is not None:
            if window._job is not None:
                window.cancel_job()
                deadline=time.monotonic()+15
                while window._job is not None and time.monotonic()<deadline:
                    QTest.qWait(25)
            if window._job is None:
                window.dirty=False
                window.canvas.cancel_pending()
                window.close()
        (output/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="visual"},ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
