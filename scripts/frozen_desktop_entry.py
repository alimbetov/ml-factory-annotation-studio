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
    a=p.parse_args()
    # Name is part of the packaging profile, not a silent fallback.
    onnx=a.onnx or Path(sys.executable).stem=="MLFactoryStudioONNX"
    if onnx: os.environ["MLF_ONNX_ONLY"]="1"
    if a.self_test is None:
        from desktop.client_shell import main as launch
        return launch()
    from PySide6.QtWidgets import QApplication
    from backend.studio.service import Studio
    from backend.studio.mock_catalog import MockCatalog,MockSession,workspace_for
    from desktop.client_shell import ClientWindow
    app=QApplication([])
    with tempfile.TemporaryDirectory(prefix="mlf-frozen-") as d:
        root=Path(d)
        authority=MockCatalog(root)
        session=MockSession("annotator-a","plants")
        with Studio(workspace_for(root,session)) as studio:
            window=ClientWindow(studio,session,authority)
            window.show()
            app.processEvents()
            assert window.isVisible()
            window.close()
    report={"status":"PASS","scope":"FROZEN_MOCK_WINDOW_SMOKE",
            "frozen":bool(getattr(sys,"frozen",False))}
    if onnx:
        import importlib.util
        import onnxruntime as ort
        report["torchAbsent"]=all(importlib.util.find_spec(n) is None for n in ("torch","torchvision"))
        report["onnxCpuProvider"]="CPUExecutionProvider" in ort.get_available_providers()
        assert report["torchAbsent"] and report["onnxCpuProvider"]
    a.self_test.write_text(json.dumps(report)+"\n",encoding="utf-8")
    return 0

if __name__=="__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
