"""Minimal cross-platform admission smoke for the R9 StudioWindow selector."""
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from desktop.keypoint_studio import KeypointContextDialog


def test_r9_context_requires_explicit_authority_and_evidence(tmp_path):
    app=QApplication.instance() or QApplication([])
    dialog=KeypointContextDialog(None,"active-asset")
    dialog.root.setText(str(tmp_path))
    dialog.user.setText("annotator-a")
    dialog.project.setText("plants")
    dialog.evidence.setText("not-a-digest")
    with pytest.raises(ValueError,match="KEYPOINT_R9_EVIDENCE"):
        dialog.context()
    dialog.evidence.setText("a"*64)
    root,session,identifier,revision,digest=dialog.context()
    assert root==tmp_path.resolve()
    assert (session.user_id,session.project_id)==("annotator-a","plants")
    assert (identifier,revision,digest)==("active-asset",1,"a"*64)
    dialog.root.setText(str(tmp_path/"missing"))
    with pytest.raises(ValueError,match="KEYPOINT_R9_ROOT"):
        dialog.context()
    dialog.close()
