"""Frozen desktop entry; no automatic downloads or workspace migration."""
import argparse
import json
import multiprocessing
from pathlib import Path
import tempfile
import sys
import os

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",type=Path,help="Local isolated frozen executable smoke report")
    p.add_argument("--onnx",action="store_true")
    p.add_argument("--qualification-input",type=Path)
    p.add_argument("--qualification-sha")
    a=p.parse_args()
    if bool(a.qualification_input)!=bool(a.qualification_sha) or (a.qualification_input and not a.self_test):
        p.error("Native qualification requires input, SHA and self-test report")
    # Name is part of the packaging profile, not a silent fallback.
    onnx=a.onnx or Path(sys.executable).stem=="MLFactoryStudioONNX"
    if onnx: os.environ["MLF_ONNX_ONLY"]="1"
    if a.self_test is None:
        from desktop.client_shell import main as launch
        return launch()
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from backend.studio.service import DesktopStudio
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from desktop.client_shell import ClientWindow
    from backend.studio.cv2d_keypoint_bootstrap import preset_definitions
    assert {len(d["slots"]) for d in preset_definitions("002002000").values()}=={5,17,21,68,468,478}
    app=QApplication([])
    with tempfile.TemporaryDirectory(prefix="mlf-frozen-") as d:
        root=Path(d)
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,str(root/"settings"))
        authority=MockCatalog(root)
        session=MockSession("annotator-a","plants")
        with DesktopStudio(workspace_for(root,session)) as studio:
            window=ClientWindow(studio,session,authority)
            window.show()
            app.processEvents()
            assert window.isVisible()
            assert window.ai_model.findData("efficientsam-int8")==-1, "Retired INT8 in packaged selector"
            assert hasattr(window,"sc_toolbar") and hasattr(window,"sc_detect")
            window.close()
    report={"status":"PASS","scope":"FROZEN_MOCK_WINDOW_SMOKE",
            "frozen":bool(getattr(sys,"frozen",False))}
    if onnx:
        import importlib.util
        import onnxruntime as ort
        report["torchAbsent"]=all(importlib.util.find_spec(n) is None for n in ("torch","torchvision"))
        report["onnxCpuProvider"]="CPUExecutionProvider" in ort.get_available_providers()
        assert report["torchAbsent"] and report["onnxCpuProvider"]
        # Verify packaged OpenCV and the production Smart Contour code, not just imports.
        import numpy as np
        from backend.studio.smart_contour import proposals,POLICY
        rgb=np.full((256,256,3),150,np.uint8);rgb[30:225,128]=35
        rows=proposals(rgb,"CRACK")
        assert rows and any(m[128,128] for m,_,_ in rows)
        report["smartContourCV"]={"policy":POLICY,"candidateCount":len(rows),"scope":"SYNTHETIC_CV_ONLY"}
    if a.qualification_input:
        if not onnx: p.error("Native inference requires ONNX-only profile")
        from scripts.qualify_native_onnx import qualify
        try:
            report["nativeInference"]=qualify(a.qualification_input,a.qualification_sha)
        except Exception as exc:
            report.update(status="FAIL",error=str(exc))
            a.self_test.write_text(json.dumps(report)+"\n",encoding="utf-8")
            return 1
    a.self_test.write_text(json.dumps(report)+"\n",encoding="utf-8")
    return 0

if __name__=="__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
