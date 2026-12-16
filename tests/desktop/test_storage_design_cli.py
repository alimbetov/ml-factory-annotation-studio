"""CLI dispatch unit checks; no claim of actual workspace measurement."""
import json
import sys

import pytest

from scripts import qualify_storage_design as q


@pytest.mark.parametrize("mode",["--fixture","--exchange-fixture","--db-copy"])
def test_storage_cli_dispatch(tmp_path,monkeypatch,mode):
    out=tmp_path/"report.json"
    args=["qualify_storage_design","--output",str(out),mode]
    if mode=="--db-copy":args.append(str(tmp_path/"closed.sqlite3"))
    monkeypatch.setattr(sys,"argv",args)
    monkeypatch.setattr(q,"inspect_tree",lambda *_:dict(sha="fixture",scanStatus="PASS",
        semanticClosure="OPEN",filesScanned=1,candidateFiles=1,candidateLines=1))
    monkeypatch.setattr(q,"git",lambda *_:b"")
    monkeypatch.setattr(q,"fixture_measurement",lambda:{"mode":"--fixture","status":"PASS"})
    monkeypatch.setattr(q,"exchange_measurement",lambda:{"mode":"--exchange-fixture","status":"PASS"})
    monkeypatch.setattr(q,"measure_closed_copy",lambda _:{"mode":"--db-copy","status":"PASS"})
    assert q.main()==0
    assert json.loads(out.read_text())["measurement"]["mode"]==mode


def test_storage_cli_rejects_multiple_modes(tmp_path,monkeypatch):
    out=tmp_path/"report.json"
    monkeypatch.setattr(sys,"argv",["qualify_storage_design","--output",str(out),
                                   "--fixture","--exchange-fixture"])
    with pytest.raises(SystemExit) as exc:q.main()
    assert exc.value.code==2 and not out.exists()
