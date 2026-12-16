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
    # Exercise the CI guard explicitly; do not inherit the runner\'s real SHA.
    fixture_sha="a"*40
    monkeypatch.setenv("GITHUB_ACTIONS","true")
    monkeypatch.setenv("GITHUB_SHA",fixture_sha)
    monkeypatch.setenv("GITHUB_RUN_ID","100")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    monkeypatch.setenv("GITHUB_JOB","inventory-test")
    monkeypatch.setattr(q,"inspect_tree",lambda *_:dict(sha=fixture_sha,scanStatus="PASS",
        semanticClosure="OPEN",filesScanned=1,candidateFiles=1,candidateLines=1))
    monkeypatch.setattr(q,"git",lambda *_:b"")
    monkeypatch.setattr(q,"fixture_measurement",lambda:{"mode":"--fixture","status":"PASS"})
    monkeypatch.setattr(q,"exchange_measurement",lambda:{"mode":"--exchange-fixture","status":"PASS"})
    monkeypatch.setattr(q,"measure_closed_copy",lambda _:{"mode":"--db-copy","status":"PASS"})
    assert q.main()==0
    report=json.loads(out.read_text())
    assert report["measurement"]["mode"]==mode
    assert report["sha"]==fixture_sha and report["trackedChanges"]==[]
    assert report["run"]=={"runId":"100","attempt":"1","job":"inventory-test"}

    # Every dispatch mode must fail before measurement or artifact publication
    # when CI provenance is absent, mismatched, or the checkout is dirty.
    out.unlink()
    def forbidden(*_):
        pytest.fail("Measurement executed before exact-SHA admission")
    for name in ("fixture_measurement","exchange_measurement","measure_closed_copy"):
        monkeypatch.setattr(q,name,forbidden)
    for expected,changes in ((None,b""),("b"*40,b""),(fixture_sha,b" M tracked.py\n")):
        if expected is None:monkeypatch.delenv("GITHUB_SHA",raising=False)
        else:monkeypatch.setenv("GITHUB_SHA",expected)
        monkeypatch.setattr(q,"git",lambda *_,changes=changes:changes)
        with pytest.raises(ValueError,match="Inventory checkout is not clean exact SHA"):
            q.main()
        assert not out.exists()


def test_storage_cli_rejects_multiple_modes(tmp_path,monkeypatch):
    out=tmp_path/"report.json"
    monkeypatch.setattr(sys,"argv",["qualify_storage_design","--output",str(out),
                                   "--fixture","--exchange-fixture"])
    with pytest.raises(SystemExit) as exc:q.main()
    assert exc.value.code==2 and not out.exists()
