import json
import zipfile
import pytest
from backend.studio.service import Studio
from backend.studio.db import transaction
from backend.studio.images import digest

def test_streamed_export_manifest_and_no_draft_blob_read(tmp_path,monkeypatch):
    import backend.studio.export as export
    with Studio(tmp_path/"work") as studio:
        draft=studio.save("demo-image",0,[{"id":"obj","categoryId":"class-1","points":[[10,10],[50,10],[50,50],[10,50]]}])
        studio.approve_mock("demo-image",draft["revision"])
        raw=studio.get_image("demo-image")
        source=tmp_path/"input.png";source.write_bytes(raw)
        omitted=studio.import_file(source)
        # A deliberately corrupted draft must not be decoded/hashed by exporter.
        with transaction(studio.db_path,write=True) as db:
            db.execute("UPDATE assets SET canonical_blob=zeroblob(1000000) WHERE id=?",(omitted["id"],))
        monkeypatch.setattr(export,"MAX_LEGACY_BYTES",1)
        with pytest.raises(ValueError,match="In-memory"):studio.export_bytes()
        target=tmp_path/"stream.zip"
        studio.export_to(target)
        with zipfile.ZipFile(target) as z:
            assert z.testzip() is None
            assert z.read("images/demo-image.png")==raw
            assert len(json.loads(z.read("instances.json"))["images"])==1
            assert json.loads(z.read("qc-report.json"))["excludedDrafts"]==1
            for line in z.read("checksums.sha256").decode().splitlines():
                sha,name=line.split("  ",1);assert digest(z.read(name))==sha
        receipt=studio.mock_submit()
        assert studio.mock_submit()==receipt
        with transaction(studio.db_path) as db:
            assert db.execute("SELECT length(archive) FROM mock_submissions").fetchone()[0]>0

def test_cancelled_stream_export_does_not_publish(tmp_path):
    with Studio(tmp_path/"work") as studio:
        draft=studio.save("demo-image",0,[{"id":"obj","categoryId":"class-1","points":[[10,10],[50,10],[50,50],[10,50]]}])
        studio.approve_mock("demo-image",draft["revision"])
        def cancelled():raise RuntimeError("cancelled")
        target=tmp_path/"cancel.zip"
        with pytest.raises(RuntimeError,match="cancelled"):studio.export_to(target,checkpoint=cancelled)
        assert not target.exists() and not list(tmp_path.glob(".mlf-export-*"))
