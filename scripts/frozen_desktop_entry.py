"""Frozen desktop entry; no automatic downloads or workspace migration."""
import argparse
import json
import multiprocessing
from pathlib import Path
import tempfile
import sys

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",type=Path,help="Local isolated frozen executable smoke report")
    a=p.parse_args()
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
    a.self_test.write_text(json.dumps({"status":"PASS","scope":"FROZEN_MOCK_WINDOW_SMOKE",
        "frozen":bool(getattr(sys,"frozen",False))})+"\n",encoding="utf-8")
    return 0

if __name__=="__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
