"""Update-Knopf unter Linux/macOS (update-unix.sh) mit dem echten Programm: Es läuft aus einem Klon, auf „GitHub“
(ein Repo daneben) kommt Neues dazu, dann „Update laden“ und „Jetzt neu starten“ über die API."""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests

pytestmark = pytest.mark.skipif(os.name == "nt" or not shutil.which("git") or not shutil.which("bash"),
                                reason="nur Linux/macOS, braucht git und bash")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "update-unix.sh"
EFFECT = "lichtsteuerung/daten/effects/test.json"


class Laptop:
    """Rechner mit dem Programm: Klon, Git ohne Name und E-Mail, laufender Server. HOME bleibt das echte:
    Mit einem fremden, leeren kam das Programm unter macOS nicht hoch."""

    def __init__(self, tmp: Path):
        self.tmp, self.repo, self.origin = tmp, tmp / "laptop", tmp / "origin.git"
        self.app = self.repo / "lichtsteuerung"
        self.logs = self.app / "daten" / "logs"
        self.share = tmp / "share"
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "XDG_", "LICHT_"))},
                    "XDG_DATA_HOME": str(self.share), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "PYTHONFAULTHANDLER": "1"}
        self.proc: subprocess.Popen | None = None
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.http = requests.Session()
        self.http.trust_env = False

    def git(self, cwd: Path, *args: str) -> str:
        ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
        return subprocess.run(["git", *ident, *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def publish(self, files: dict[str, str | None], msg: str) -> None:
        """Neuer Stand auf „GitHub“ (None = Datei löschen)."""
        other = self.tmp / "other"
        if not other.exists():
            self.git(self.tmp, "clone", "-q", str(self.origin), str(other))
        self.git(other, "pull", "-q")
        for name, text in files.items():
            if text is None:
                (other / name).unlink()
            else:
                (other / name).parent.mkdir(parents=True, exist_ok=True)
                (other / name).write_text(text, encoding="utf-8")
        self.git(other, "add", "-A")
        self.git(other, "commit", "-q", "-m", msg)
        self.git(other, "push", "-q", "origin", "HEAD:main")

    def api(self, method: str, path: str) -> dict:
        r = self.http.request(method, f"http://127.0.0.1:{self.port}{path}", timeout=30)
        assert r.ok, r.text
        return r.json()

    def start(self, python: str = sys.executable) -> dict:
        self.out = open(self.tmp / "ausgabe.txt", "w", encoding="utf-8")
        self.proc = subprocess.Popen([python, "-m", "lichtsteuerung", "serve", "--port", str(self.port)],
                                     cwd=self.app, env=self.env, stdout=self.out, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL)
        return self.wait_started(None)

    def output(self) -> str:
        return (self.tmp / "ausgabe.txt").read_text(encoding="utf-8")

    def wait_started(self, before: float | None, seconds: float = 60) -> dict:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            assert self.proc.poll() is None, self.output()
            try:
                v = self.api("GET", "/api/version")
                if v["started"] != before:
                    return v
            except requests.RequestException:
                pass
            time.sleep(0.1)
        self.proc.send_signal(signal.SIGABRT)   # faulthandler schreibt dann, wo es hängt
        self.proc.wait(timeout=20)
        raise AssertionError("Programm kommt nicht wieder:\n" + self.output())

    def update(self) -> dict:
        """„Update laden“, warten, „Jetzt neu starten“, warten. Rückgabe: Stand nach dem Neustart."""
        self.api("POST", "/api/update/laden")
        end = time.monotonic() + 60
        while (p := self.api("GET", "/api/update/stand"))["state"] == "loading" and time.monotonic() < end:
            time.sleep(0.1)
        assert p["state"] == "ready", p
        r = self.api("POST", "/api/update/neustart")
        self.wait_started(r["started"])
        return self.api("GET", "/api/update/stand")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc:
            self.out.close()


@pytest.fixture
def laptop(tmp_path):
    lap = Laptop(tmp_path)
    src = tmp_path / "src"
    for name in ("lichtsteuerung", "installer", "requirements.txt", "update-unix.sh", "CHANGELOG.md"):
        s, d = ROOT / name, src / "lichtsteuerung" / name
        d.parent.mkdir(parents=True, exist_ok=True)
        if s.is_dir():
            shutil.copytree(s, d, ignore=shutil.ignore_patterns("__pycache__", "build"))
        else:
            shutil.copy2(s, d)
    (src / EFFECT).parent.mkdir(parents=True)
    (src / EFFECT).write_text('{"von": "GitHub"}\n')
    (src / "lichtsteuerung/daten/settings.json").write_text(json.dumps({"git": {"push": False}}))
    (src / ".gitignore").write_text("__pycache__/\n")
    lap.git(src, "init", "-q", "-b", "main")
    lap.git(src, "add", "-A")
    lap.git(src, "commit", "-q", "-m", "Start")
    lap.git(tmp_path, "clone", "-q", "--bare", str(src), str(lap.origin))
    lap.git(tmp_path, "clone", "-q", str(lap.origin), str(lap.repo))
    yield lap
    lap.stop()


def test_button_updates_and_restarts_in_place(laptop):
    laptop.start()
    pid = laptop.proc.pid
    (laptop.repo / EFFECT).write_text('{"von": "Laptop"}\n')              # beide ändern dieselbe Stelle
    laptop.publish({"lichtsteuerung/neu.txt": "neu", EFFECT: '{"von": "Zuhause"}\n'}, "Effekte: neue Ebene")
    assert laptop.update()["state"] == "idle"
    assert (laptop.app / "neu.txt").read_text() == "neu"
    assert (laptop.repo / EFFECT).read_text() == '{"von": "Laptop"}\n'    # dieser Rechner gewinnt
    assert laptop.git(laptop.repo, "status", "--porcelain") == ""
    assert laptop.git(laptop.repo, "rev-list", "--count", "HEAD..@{u}") == "0"
    backup = laptop.share / "lichtsteuerung/daten-vor-update"
    assert (backup / "effects/test.json").read_text() == '{"von": "Laptop"}\n' and not (backup / "logs").exists()
    # Gleicher Prozess: das Terminal bzw. der Autostart-Dienst merkt nichts vom Tausch
    assert laptop.proc.pid == pid and laptop.proc.poll() is None
    assert "Update fertig" in (laptop.logs / "update.log").read_text(encoding="utf-8")
    assert "Update fertig" in laptop.output()
    assert laptop.api("GET", "/api/update?force=1")["available"] is False
    # Und gleich nochmal: der Knopf geht auch im neu gestarteten Programm
    laptop.publish({"lichtsteuerung/neu.txt": "noch neuer"}, "Noch etwas")
    assert laptop.update()["state"] == "idle"
    assert (laptop.app / "neu.txt").read_text() == "noch neuer"


def test_failed_update_starts_old_version_and_tells_why(laptop):
    laptop.start()
    (laptop.repo / EFFECT).write_text('{"von": "Laptop"}\n')
    laptop.publish({"lichtsteuerung/neu.txt": "neu", EFFECT: None}, "Effekt gelöscht")   # löst git nicht von selbst
    p = laptop.update()
    assert p["state"] == "error" and "nicht einsetzen" in p["error"] and "alte Version" in p["error"]
    assert any("CONFLICT" in ln or "KONFLIKT" in ln for ln in p["log"]), p["log"]
    assert not (laptop.app / "neu.txt").exists()
    assert (laptop.repo / EFFECT).read_text() == '{"von": "Laptop"}\n'
    assert laptop.git(laptop.repo, "symbolic-ref", "--short", "HEAD") == "main"      # kein halber Rebase
    assert laptop.git(laptop.repo, "status", "--porcelain") == ""
    assert not (laptop.logs / "update-fehler.txt").exists()                          # nur einmal melden


def test_failed_packages_leave_the_old_version_untouched(laptop):
    """Pakete kommen vor dem neuen Stand: ohne Netz bleibt alles, wie es war."""
    head = laptop.git(laptop.repo, "rev-parse", "HEAD")
    laptop.publish({"lichtsteuerung/requirements.txt": "gibt-es-nicht @ file:///gibt/es/nicht\n"}, "Pakete")
    laptop.git(laptop.repo, "fetch", "-q")
    fake = laptop.tmp / "python"          # statt des Programms: zeigt nur, womit es gestartet würde
    fake.write_text(f'#!/bin/sh\n[ "$2" = lichtsteuerung ] && echo "START $*" && exit 0\nexec "{sys.executable}" "$@"\n')
    fake.chmod(0o755)
    logs = laptop.tmp / "logs"
    r = subprocess.run(["bash", str(laptop.app / "update-unix.sh"), "--python", str(fake), "--logs", str(logs),
                        "--pakete", "--", "serve", "--data", "mit leerzeichen"], cwd=laptop.app, env=laptop.env,
                       capture_output=True, text=True)
    assert r.returncode == 0 and "START -m lichtsteuerung serve --data mit leerzeichen" in r.stdout, r.stdout + r.stderr
    assert "Pakete" in (logs / "update-fehler.txt").read_text(encoding="utf-8")
    assert laptop.git(laptop.repo, "rev-parse", "HEAD") == head


def test_script_by_hand_only_explains(tmp_path):
    r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 2 and "install-unix.sh" in r.stdout
    assert os.access(SCRIPT, os.X_OK)
