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
