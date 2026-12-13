"""Launcher routing tests: no subprocess or actual GUI launch."""
import sys
from pathlib import Path

import pytest

from scripts import desktop_pilot as pilot

@pytest.mark.parametrize("flags,module", [
    ([], "desktop.client_shell"),
    (["--client-shell"], "desktop.client_shell"),
    (["--legacy-editor"], "desktop.app"),
])
def test_launcher_routes(monkeypatch, tmp_path, flags, module):
    monkeypatch.setattr(pilot, "VENV", tmp_path)
    executable = tmp_path / ("Scripts/python.exe" if pilot.os.name == "nt" else "bin/python")
    executable.parent.mkdir()
    executable.touch()
    calls = []
    monkeypatch.setattr(pilot.subprocess, "run", lambda cmd, **kwargs: calls.append((cmd, kwargs)))
    monkeypatch.setattr(sys, "argv", ["desktop_pilot.py", "--launch", *flags])
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pilot.main()
    assert calls[0][0] == [str(executable), "-m", module]
    assert "QT_QPA_PLATFORM" not in calls[0][1]["env"]

def test_workspace_scope(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["desktop_pilot.py", "--launch", "--workspace", str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        pilot.main()
    assert exc.value.code == 2


@pytest.mark.parametrize("flags,sam,efficient",[
    ([],False,False),(["--sam"],True,False),
    (["--efficient"],False,True),(["--sam","--efficient"],True,True),
])
def test_setup_model_profiles(monkeypatch,tmp_path,flags,sam,efficient):
    monkeypatch.setattr(pilot,"VENV",tmp_path)
    monkeypatch.setattr(pilot.platform,"system",lambda:"Linux")
    executable=tmp_path/("Scripts/python.exe" if pilot.os.name=="nt" else "bin/python")
    executable.parent.mkdir(); executable.touch()
    calls=[]
    monkeypatch.setattr(pilot.subprocess,"run",lambda cmd,**kwargs:calls.append((cmd[1:],kwargs)))
    models=tmp_path/"models"
    monkeypatch.setattr(sys,"argv",["desktop_pilot.py","--setup","--models",str(models),*flags])
    pilot.main()
    cmds=[cmd for cmd,_ in calls]
    assert ["-m","pip","install","-r","backend/requirements-onnx.txt" if efficient else "backend/requirements.txt"] in cmds
    assert [cmd[2] for cmd in cmds if cmd[:2]==["-m","scripts.download_sam_weights"]]==(["tiny","small"] if sam else [])
    assert [cmd[2] for cmd in cmds if cmd[:2]==["-m","scripts.download_efficient_weights"]]==(["efficientsam-fp32","efficientsam-int8"] if efficient else [])
    assert cmds[-1]==["-m","pip","check"]
    assert all(kw["env"]["MLF_MODELS"]==str(models.resolve()) for _,kw in calls)


def test_efficient_setup_only(monkeypatch):
    monkeypatch.setattr(sys,"argv",["desktop_pilot.py","--launch","--efficient"])
    with pytest.raises(SystemExit) as exc:
        pilot.main()
    assert exc.value.code==2

def test_onnx_launch_is_separate(monkeypatch,tmp_path):
    monkeypatch.setattr(pilot,"VENV_ONNX",tmp_path)
    executable=tmp_path/("Scripts/python.exe" if pilot.os.name=="nt" else "bin/python")
    executable.parent.mkdir();executable.touch()
    calls=[]
    monkeypatch.setattr(pilot.subprocess,"run",lambda cmd,**kw:calls.append((cmd,kw)))
    monkeypatch.setattr(sys,"argv",["desktop_pilot.py","--launch","--onnx"])
    pilot.main()
    assert calls[0][0][1]=="-c"
    assert calls[-1][0]==[str(executable),"-m","desktop.client_shell"]
    assert all(kw["env"]["MLF_ONNX_ONLY"]=="1" for _,kw in calls)


def test_onnx_rejects_torch_setup(monkeypatch):
    monkeypatch.setattr(sys,"argv",["desktop_pilot.py","--setup","--onnx","--sam"])
    with pytest.raises(SystemExit) as exc:
        pilot.main()
    assert exc.value.code==2
