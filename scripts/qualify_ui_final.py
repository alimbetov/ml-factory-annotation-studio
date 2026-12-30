"""Actual Qt main-screen captures on synthetic MOCK; not physical UAT.
Strict coverage: 22 screens x two logical sizes x two themes per DPR process.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import os
import platform
import time
import hashlib
import io
from types import SimpleNamespace
import numpy as np
from PIL import Image
from pathlib import Path
from PySide6.QtCore import QSettings,Qt,QCoreApplication,QEvent
from PySide6.QtWidgets import QApplication,QAbstractButton,QLabel,QComboBox,QLineEdit,QSpinBox,QDialog,QWidget
from PySide6.QtGui import QFontDatabase,QFontMetrics
from PySide6.QtTest import QTest
from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
from backend.studio.service import DesktopStudio
from desktop.client_shell import ClientWindow,DemoEntry,ReviewDialog,TaxonomyAdminDialog
from desktop.connection_dialog import ConnectionDialog
from desktop.connection_profile import ConnectionProfile
from desktop.dataset_manager import DatasetManagerDialog
from desktop.studio_theme import studio_style
from desktop.cv2d_task_dialog import TaskFactsDialog
from desktop.video_preview_ui import ReviewDialog as VideoReviewDialog
from backend.studio.project_taxonomy import TaxonomyAuthority
from backend.studio.cv2d_task_policy import PROFILES,build_policy
from backend.studio.training_class_mapping import digest
from backend.studio.segmentation import ImageIdentity,Proposal
from backend.studio.cv2d_video_preview import BoundFrame
from backend.studio.video_onnx_cpu import MODEL,model_fingerprint

SIZES=((1280,800),(1440,900))
THEMES=("dark","light")

def capture(widget,screen,size,theme,output):
    widget.resize(*size);widget.show()
    QApplication.processEvents();QTest.qWait(30)
    clipped=[];glyphs=[]
    for control in [
        w for kind in (QAbstractButton,QLabel,QComboBox,QLineEdit,QSpinBox) for w in widget.findChildren(kind)]:
        if not control.isVisibleTo(widget):continue
        # Scroll viewport children can legitimately extend beyond the viewport.
        ancestor=control.parentWidget();scroll=False
        while ancestor is not None and ancestor is not widget:
            if ancestor.objectName()=="qt_scrollarea_viewport":scroll=True;break
            ancestor=ancestor.parentWidget()
        if scroll:continue
        rect=control.rect()
        if not widget.rect().contains(control.mapTo(widget,rect.topLeft())) or not widget.rect().contains(control.mapTo(widget,rect.bottomRight())):
            clipped.append(control.objectName() or type(control).__name__)
        if isinstance(control,(QAbstractButton,QLabel,QComboBox)):
            value=control.currentText() if isinstance(control,QComboBox) else control.text()
            fm=QFontMetrics(control.font())
            for ch in set(value):
                if ch.isprintable() and not ch.isspace() and not fm.inFontUcs4(ord(ch)):
                    glyphs.append(f"U+{ord(ch):04X}")
    pix=widget.grab()
    name=f"{screen}-{size[0]}x{size[1]}-{theme}.png"
    if not pix.save(str(output/name),"PNG"):raise RuntimeError("Screenshot failed")
    actual=[widget.width(),widget.height()]
    return dict(screen=screen,requested=list(size),actual=actual,theme=theme,dpr=pix.devicePixelRatio(),widgetDpr=widget.devicePixelRatioF(),
                clippedControls=clipped,missingGlyphs=sorted(set(glyphs)),screenshot=name,
                passCriteria=actual==list(size) and not clipped and not glyphs)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("output",type=Path)
    p.add_argument("--sizes",nargs="+",default=[f"{w}x{h}" for w,h in SIZES],
                   help="Exact requested logical sizes; physical window clamping remains a failure")
    a=p.parse_args()
    try:
        sizes=tuple(tuple(int(v) for v in size.lower().split("x")) for size in a.sizes)
        if len(set(sizes))!=len(sizes) or any(len(size)!=2 or min(size)<320 or max(size)>7680 for size in sizes):
            raise ValueError
    except ValueError:
        p.error("sizes must be unique WIDTHxHEIGHT values between 320 and 7680")
    output=a.output.resolve();output.mkdir(parents=True,exist_ok=False)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,str(output/"settings"))
    app=QApplication([])
    if platform.system()=="Windows" and app.platformName()=="offscreen":
        for name in ("segoeui.ttf","segoeuib.ttf","arial.ttf"):
            path=Path(os.environ.get("WINDIR",r"C:\Windows"))/"Fonts"/name
            if path.is_file():QFontDatabase.addApplicationFont(str(path))
    report=dict(sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                scope="QT_MAIN_AND_CV2D_SCREENS_NOT_PHYSICAL_UAT",qtPlatform=app.platformName(),
                configuredScaleFactor=os.environ.get("QT_SCALE_FACTOR","1"),
                status="FAIL",expected=22*len(sizes)*len(THEMES),rows=[])
    authority=MockCatalog(output/"fixture")
    session=MockSession("annotator-a","plants")
    studio=DesktopStudio(workspace_for(authority.root,session));window=None;dialogs=[];video_parent=None
    try:
        window=ClientWindow(studio,session,authority)
        pages=[("incoming",window.incoming),("taxonomy",window.taxonomy_page),("workspace",window.workspace_page),
               ("editor",window.editor_page),("transfers",window.transfers_page),("qc",window.qc_page),
               ("outgoing",window.outgoing),("outbox",window.outbox_page),("history",window.history)]
        dialogs=[("login",DemoEntry()),("connection",ConnectionDialog(ConnectionProfile(),None)),
                 ("reviewer",ReviewDialog(authority)),("taxonomy-admin",TaxonomyAdminDialog(authority)),
                 ("dataset",DatasetManagerDialog(authority,"reviewer-plants"))]
        dataset=dialogs[-1][1]
        deadline=time.monotonic()+10
        while dataset.job is not None and time.monotonic()<deadline:
            QApplication.processEvents();time.sleep(.01)
        if dataset.job is not None:raise RuntimeError("Dataset fixture load timeout")
        # Separate visual-only mlH915 fixture; policies are built from real taxonomy,
        # not asserted as published or independently reviewed project data.
        cv_authority=MockCatalog(output/"cv2d-fixture",mlh915=True)
        d,t=TaxonomyAuthority(cv_authority).current(session)
        policies=[]
        for profile in PROFILES:
            raw=build_policy(d,t,profile,domain="visual-fixture",guideline_version="1",
                guideline_text="Проверьте сохранённую геометрию и явно подтвердите факты.",
                classification_mode="MULTI_LABEL" if profile=="CLASSIFICATION" else None)
            policies.append((digest(raw),json.loads(raw)))
        for i,(_,policy) in enumerate(policies):
            facts=TaskFactsDialog(policies);facts.selector.setCurrentIndex(i);facts.include.setChecked(True)
            dialogs.append(("task-"+policy["taskProfile"].lower(),facts))
        # Visual fixture for existing native dialog: one candidate, one lost frame.
        video_parent=QWidget();buf=io.BytesIO();Image.new("RGB",(224,160),(30,70,95)).save(buf,format="PNG")
        image=buf.getvalue();video_parent.studio=SimpleNamespace(get_image=lambda identifier:image)
        results=[]
        for i in range(2):
            ident=ImageIdentity(str(i),hashlib.sha256(image).hexdigest(),0,224,160)
            frame=BoundFrame(ident,"source",1,"a"*64,"video",i,i*1000,("p","tax","1","b"*64))
            mask=np.zeros((160,224),np.uint8);mask[40:100,60:140]=1
            proposal=Proposal.from_mask(ident,"damage",mask,MODEL,model_fingerprint(),.9) if i==0 else None
            results.append((frame,{"track1":proposal}))
        dialogs.append(("video-preview",VideoReviewDialog(video_parent,results)))
        for theme in THEMES:
            window.theme_choice.setCurrentIndex(window.theme_choice.findData(theme))
            for size in sizes:
                for name,page in pages:
                    window.open_page(page)
                    if window.pages.currentWidget() is not page:raise RuntimeError("Navigation failed "+name)
                    report["rows"].append(capture(window,name,size,theme,output))
                window.outgoing_mode.setCurrentIndex(window.outgoing_mode.findData("CV2D"))
                window.open_page(window.outgoing)
                report["rows"].append(capture(window,"outgoing-cv2d",size,theme,output))
                window.outgoing_mode.setCurrentIndex(window.outgoing_mode.findData("V2"))
            window.hide()
            for name,dialog in dialogs:
                dialog.setStyleSheet(studio_style(theme))
                for size in sizes:report["rows"].append(capture(dialog,name,size,theme,output))
                dialog.hide()
        keys={(r["screen"],tuple(r["requested"]),r["theme"]) for r in report["rows"]}
        expected={(name,size,theme) for name,_ in pages+dialogs+[("outgoing-cv2d",None)] for size in sizes for theme in THEMES}
        dpr=float(os.environ.get("QT_SCALE_FACTOR","1"))
        report["passed"]=sum(r["passCriteria"] and
            r["dpr"]==(dpr if app.platformName()=="offscreen" else r["widgetDpr"]) for r in report["rows"])
        report["status"]="PASS" if keys==expected and len(report["rows"])==report["expected"]==report["passed"] else "FAIL"
    finally:
        for _,dialog in dialogs:dialog.close()
        if video_parent is not None:video_parent.close()
        if window is not None:window.close()
        studio.close()
        (output/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print("UI_FINAL "+json.dumps(report,ensure_ascii=True),flush=True)
    if report["status"]!="PASS":raise SystemExit(1)

if __name__=="__main__":main()
