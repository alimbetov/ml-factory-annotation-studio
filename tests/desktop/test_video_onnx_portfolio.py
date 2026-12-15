"""Portfolio policy and pinned video graph verification (no network)."""
import hashlib
import pytest
from backend.studio.segmentation_registry import ENGINES,desktop_engine_ids,VIDEO_ENGINE_IDS
from scripts.qualify_video_onnx_preflight import verify_graphs,PACKS

def test_desktop_portfolio():
    assert "mobilesam" in ENGINES # retained legacy adapter, not exposed to user
    assert "mobilesam" not in desktop_engine_ids()
    assert "mobilesam" not in desktop_engine_ids(onnx_only=True)
    assert desktop_engine_ids(onnx_only=True)==("sam21-tiny-onnx-fp32","sam21-small-onnx-fp32","grabcut","efficientsam-fp32","efficientsam-int8")
    assert all(ENGINES[m].runtime!="torch" for m in desktop_engine_ids(onnx_only=True))
    assert desktop_engine_ids()[:2]==("tiny","small")

def test_video_graph_inventory(tmp_path):
    assert set(PACKS)=={"sam21-tiny"}
    assert VIDEO_ENGINE_IDS==("sam21-tiny-video-onnx",)
    for spec in PACKS.values():
        assert len(spec["revision"])==40 and len(spec["graphs"])==4
        assert all(len(x)==64 for x in spec["graphs"].values())
    p=tmp_path/"test.onnx";p.write_bytes(b"fixture")
    spec={"graphs":{"test.onnx":hashlib.sha256(b"fixture").hexdigest()},"limit":100}
    assert verify_graphs(tmp_path,spec)["test.onnx"]["bytes"]==7
    p.write_bytes(b"corrupt")
    with pytest.raises(ValueError,match="SHA256"):verify_graphs(tmp_path,spec)

def test_actual_desktop_model_selector(tmp_path,monkeypatch):
    from PySide6.QtWidgets import QApplication
    from backend.studio.service import Studio
    from desktop.app import StudioWindow
    app=QApplication.instance() or QApplication([])
    for onnx_only in (False,True):
        monkeypatch.setenv("MLF_ONNX_ONLY","1" if onnx_only else "0")
        with Studio(tmp_path/str(onnx_only)) as studio:
            window=StudioWindow(studio)
            try:
                assert tuple(window.ai_model.itemData(i) for i in range(window.ai_model.count()))==desktop_engine_ids(onnx_only=onnx_only)
            finally:window.close()
