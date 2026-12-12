"""Installer für Linux/macOS: Skript ist gültiges Bash, kennt seine Optionen; macOS-Autostart als LaunchAgent."""

import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

from lichtsteuerung import service

SCRIPT = Path(__file__).parent.parent / "installer" / "install-unix.sh"


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash")
def test_script_is_valid_bash_and_has_help():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0
    out = subprocess.run(["bash", str(SCRIPT), "--help"], capture_output=True, text=True)
    assert out.returncode == 0 and "--dir" in out.stdout and "--yes" in out.stdout
    bad = subprocess.run(["bash", str(SCRIPT), "--gibtsnicht"], capture_output=True, text=True)
    assert bad.returncode == 2


def test_script_never_uses_sudo_itself():
    for line in SCRIPT.read_text(encoding="utf-8").splitlines():
        code = line.split("#", 1)[0]
        if "sudo" in code:
            assert "echo" in code or "fail" in code, line   # nur als Hinweis, nie ausgeführt


def test_launchd_plist_is_valid_and_restarts_after_crash(tmp_path):
    data = tmp_path / "daten & mehr"
    xml = service.launchd_plist(data, 8081, data / "logs" / "l.log")
    d = plistlib.loads(xml.encode())
    assert d["Label"] == "de.lichtsteuerung" and d["RunAtLoad"] is True
    assert d["KeepAlive"] == {"SuccessfulExit": False}      # nach „Beenden“ bleibt es aus
    args = d["ProgramArguments"]
    assert args[1:4] == ["-m", "lichtsteuerung", "serve"] and str(data) in args and "8081" in args
