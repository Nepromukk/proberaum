"""Update-Knopf: GitHub-Stand prüfen und das Update-Skript starten (echter Ablauf unter Linux: test_update_unix.py)."""
import json
import shutil
import subprocess
import sys
import time

import pytest

from lichtsteuerung.updater import Updater

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git fehlt")


def git(cwd, *args):
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "PATH": __import__("os").environ["PATH"], "HOME": str(cwd)}
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


@pytest.fixture
def repos(tmp_path):
    """origin (bare), laptop = Klon mit update-windows.bat, other = zweiter Klon, der Neues hochlädt."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    laptop = tmp_path / "laptop"
    git(tmp_path, "clone", "-q", str(origin), str(laptop))
    (laptop / "update-windows.bat").write_text("@echo off\r\n")
    git(laptop, "add", "-A")
    git(laptop, "commit", "-q", "-m", "Start")
    git(laptop, "push", "-q", "-u", "origin", "HEAD:main")
    git(laptop, "branch", "-q", "--set-upstream-to=origin/main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(origin), str(other))
    return laptop, other


def test_check_finds_new_commits(repos):
    laptop, other = repos
    upd = Updater(laptop, windows=True)
    res = upd.check(force=True)
    assert res["error"] is None and res["available"] is False and res["behind"] == 0
    assert res["can_run"] is True and res["current"]
    (other / "neu.txt").write_text("x")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "Playlists: neuer Knopf")
    git(other, "push", "-q", "origin", "HEAD:main")
    assert upd.check()["cached"] is True          # ohne Knopfdruck nicht gleich wieder fragen
    res = upd.check(force=True)
    assert res["available"] is True and res["behind"] == 1
    assert res["commits"] == ["Playlists: neuer Knopf"]


def test_check_without_upstream_or_repo(tmp_path, repos):
    laptop, _ = repos
    git(laptop, "checkout", "-q", "-b", "eigener-zweig")
    assert "Gegenstück" in Updater(laptop, windows=True).check(force=True)["error"]
    plain = tmp_path / "plain"
    plain.mkdir()
    assert "kein Git-Repo" in Updater(plain, windows=True).check(force=True)["error"]


def test_start_only_on_windows(repos):
    laptop, _ = repos
    with pytest.raises(RuntimeError, match="nur unter Windows"):
        Updater(laptop, windows=False).start(8080)
    (laptop / "update-windows.bat").unlink()
    with pytest.raises(RuntimeError, match="fehlt"):
        Updater(laptop, windows=True).start(8080)


def test_start_launches_script(repos, monkeypatch):
    laptop, _ = repos
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    upd = Updater(laptop, windows=True)
    upd.start(8081)
    args, kw = calls[0]
    assert args[:2] == ["cmd.exe", "/c"] and args[2].endswith("update-windows.bat")
    assert args[3:] == ["8081", "auto"] and kw["cwd"] == laptop
    assert upd.started


def test_update_api(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core

    class Fake:
        def __init__(self):
            self.port = None

        def check(self, force=False):
            return {"available": True, "behind": 2, "commits": ["a", "b"], "force": force}

        def prepared(self):
            return {"state": "idle"}

        def start(self, port):
            if getattr(self, "fail", False):
                raise RuntimeError("geht nicht")
            self.port = port

    core = Core(tmp_path / "daten", use_git=False)
    app, _ = create_app(core)
    fake = Fake()
    app.config["UPDATER"] = fake
    app.config["PORT"] = 8085
    c = app.test_client()
    assert c.get("/api/update").json["force"] is False
    assert c.get("/api/update").json["prepared"] == {"state": "idle"}
    assert c.get("/api/update?force=1").json["behind"] == 2
    assert c.post("/api/update").json == {"ok": True, "port": 8085} and fake.port == 8085
    fake.fail = True
    r = c.post("/api/update")
    assert r.status_code == 400 and "geht nicht" in r.json["error"]


def push_change(other, name="neu.txt", text="x", msg="Effekte: neue Ebene"):
    (other / name).write_text(text)
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", msg)
    git(other, "push", "-q", "origin", "HEAD:main")


@pytest.fixture
def launches(monkeypatch):
    """Nur den Start von cmd.exe abfangen, git läuft echt weiter."""
    calls, real = [], subprocess.Popen

    def popen(args, *a, **kw):
        if args and args[0] == "cmd.exe":
            calls.append((args, kw))
            return None
        return real(args, *a, **kw)
    monkeypatch.setattr(subprocess, "Popen", popen)
    return calls


def wait_prepared(upd):
    t0 = time.monotonic()
    while upd.prepared()["state"] == "loading" and time.monotonic() - t0 < 20:
        time.sleep(0.05)
    return upd.prepared()


def test_prepare_then_quick_restart(repos, launches):
    """„Update laden“ holt nur, der Programmordner bleibt unverändert; der Neustart startet das Skript schnell."""
    laptop, other = repos
    calls = launches
    upd = Updater(laptop, windows=True)
    with pytest.raises(RuntimeError, match="Erst"):
        upd.restart(8080, pid=1)
    upd.prepare()
    assert wait_prepared(upd)["state"] == "none"          # nichts Neues
    push_change(other)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=laptop, capture_output=True, text=True).stdout
    assert upd.prepare()["state"] == "loading"
    p = wait_prepared(upd)
    assert p["state"] == "ready" and p["behind"] == 1 and p["commits"] == ["Effekte: neue Ebene"]
    assert p["pip_after_stop"] is False and p["target"]
    assert not (laptop / "neu.txt").exists()               # läuft weiter mit dem alten Stand
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=laptop, capture_output=True, text=True).stdout == head
    assert upd.restart(8081, pid=4242) == {"pip": False}
    args, kw = calls[0]
    assert args[:2] == ["cmd.exe", "/c"] and args[2].endswith("update-windows.bat")
    assert args[3:] == ["8081", "neustart", "4242"] and kw["cwd"] == laptop
    assert upd.prepared()["state"] == "restarting"
    assert upd.prepare()["state"] == "restarting"          # zweimal drücken startet nichts doppelt


def test_unix_hands_over_to_script(repos, launches, monkeypatch, tmp_path):
    """Linux/macOS: Der Neustart startet nichts nebenher, sondern merkt vor, wodurch sich das Programm am Ende ersetzt."""
    laptop, other = repos
    upd = Updater(laptop, windows=False, log_dir=tmp_path / "logs")
    res = upd.check(force=True)
    assert res["can_run"] is False and "update-unix.sh" in res["hint"] and res["window"] is False
    (laptop / "update-unix.sh").write_text("#!/usr/bin/env bash\n")
    push_change(other)
    upd.prepare()
    assert wait_prepared(upd)["state"] == "ready" and upd.takeover is None
    monkeypatch.setattr(sys, "argv", ["/x/__main__.py", "serve", "--port", "8081"])
    monkeypatch.setattr(sys, "prefix", "/x/venv")
    assert upd.restart(8081) == {"pip": False} and launches == []
    cmd = upd.takeover
    assert cmd[0].endswith("bash") and cmd[1] == str(laptop / "update-unix.sh")
    assert cmd[cmd.index("--") + 1:] == ["serve", "--port", "8081"]          # startet wieder mit denselben Optionen
    assert cmd[cmd.index("--venv") + 1] == "/x/venv" and "--pakete" not in cmd
    assert cmd[cmd.index("--logs") + 1] == str(tmp_path / "logs")


def test_unix_repairs_environment_after_system_python_update(repos):
    laptop, other = repos
    (laptop / "update-unix.sh").write_text("#!/usr/bin/env bash\n")
    push_change(other)
    upd = Updater(laptop, windows=False)
    upd._env_fits = lambda: False
    upd.prepare()
    assert wait_prepared(upd)["pip_after_stop"] is True                      # der Dialog kündigt die längere Pause an
    upd.restart(8080)
    assert "--pakete" in upd.takeover


def test_failed_update_is_reported_once(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "update-fehler.txt").write_text("Grund.\n", encoding="utf-8")
    (logs / "update.log").write_text("\n".join(f"Zeile {i}" for i in range(40)), encoding="utf-8")
    p = Updater(tmp_path, log_dir=logs).prepared()
    assert p["state"] == "error" and "Grund." in p["error"] and p["log"][-1] == "Zeile 39" and len(p["log"]) == 15
    assert Updater(tmp_path, log_dir=logs).prepared() == {"state": "idle"}


def test_prepare_error_shows_in_state(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "update-windows.bat").write_text("@echo off\r\n")
    upd = Updater(plain, windows=True)
    upd.prepare()
    p = wait_prepared(upd)
    assert p["state"] == "error" and "kein Git-Repo" in p["error"]


class FakePip:
    """pip-Aufrufe aufzeichnen; --dry-run meldet die Pakete aus todo als nötig."""

    def __init__(self, todo, fail_install=False):
        self.todo, self.fail_install, self.calls = todo, fail_install, []

    def __call__(self, *args, timeout=600):
        self.calls.append(args)
        if "--dry-run" in args:
            report = {"install": [{"metadata": {"name": n}} for n in self.todo]}
            return subprocess.CompletedProcess(args, 0, json.dumps(report), "")
        return subprocess.CompletedProcess(args, 1 if self.fail_install else 0, "", "")


def test_new_packages_install_while_running(repos, launches):
    laptop, other = repos
    (laptop / "requirements.txt").write_text("flask\n")
    git(laptop, "add", "-A")
    git(laptop, "commit", "-q", "-m", "Pakete")
    git(laptop, "push", "-q", "origin", "HEAD:main")
    git(other, "pull", "-q", "origin", "main")
    push_change(other, "requirements.txt", "flask\ngibt-es-nicht-paket\n", "Neues Paket")
    calls = launches
    upd = Updater(laptop, windows=True)
    upd._pip = pip = FakePip(["gibt-es-nicht-paket"])
    upd.prepare()
    p = wait_prepared(upd)
    assert p["state"] == "ready" and p["pip_after_stop"] is False and p["installed"] == ["gibt-es-nicht-paket"]
    assert any("--dry-run" in c for c in pip.calls) and pip.calls[-1][:2] == ("install", "-q")
    assert upd.restart(8080, pid=7) == {"pip": False} and calls[0][0][-1] == "7"


def test_package_upgrade_waits_for_restart(repos, launches):
    """Ein schon geladenes Paket erneuern geht unter Windows erst nach dem Beenden: Skript bekommt „pip“."""
    laptop, other = repos
    push_change(other, "requirements.txt", "pytest>=999\n", "Paket erneuern")
    calls = launches
    upd = Updater(laptop, windows=True)
    upd._pip = pip = FakePip(["pytest"])
    upd.prepare()
    p = wait_prepared(upd)
    assert p["state"] == "ready" and p["pip_after_stop"] is True and p["installed"] == []
    assert len(pip.calls) == 1                             # nur nachgesehen, nichts installiert
    assert upd.restart(8080, pid=7) == {"pip": True}
    assert calls[0][0][3:] == ["8080", "neustart", "7", "pip"]


def test_failed_package_install_falls_back_to_restart(repos):
    laptop, other = repos
    push_change(other, "requirements.txt", "gibt-es-nicht-paket\n", "Neues Paket")
    upd = Updater(laptop, windows=True)
    upd._pip = FakePip(["gibt-es-nicht-paket"], fail_install=True)
    upd.prepare()
    assert wait_prepared(upd)["pip_after_stop"] is True


def test_update_prepare_and_restart_api(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core

    class Fake:
        fail = False

        def check(self, force=False):
            return {"available": True, "behind": 1, "commits": ["a"]}

        def prepared(self):
            return {"state": "ready"}

        def prepare(self):
            if self.fail:
                raise RuntimeError("geht nicht")
            return {"state": "loading", "step": "…"}

        def restart(self, port):
            if self.fail:
                raise RuntimeError("geht nicht")
            self.port = port
            return {"pip": False}

    core = Core(tmp_path / "daten", use_git=False)
    app, _ = create_app(core)
    fake = Fake()
    app.config["UPDATER"] = fake
    app.config["PORT"] = 8086
    c = app.test_client()
    assert c.post("/api/update/neustart").status_code == 503     # ohne Server (Tests) kein Neustart
    stopped = []
    app.config["SHUTDOWN"] = lambda: stopped.append(1)
    assert c.post("/api/update/laden").json["state"] == "loading"
    assert c.get("/api/update/stand").json == {"state": "ready"}
    r = c.post("/api/update/neustart").json
    assert r["ok"] is True and r["port"] == 8086 and r["pip"] is False and r["started"] > 0
    assert fake.port == 8086 and core.push_on_exit is False
    assert (core.store.path / "logs" / "STOP").exists()          # Autostart-Wächter startet nicht selbst neu
    time.sleep(0.5)
    assert stopped == [1]
    fake.fail = True
    assert c.post("/api/update/laden").status_code == 400
    r = c.post("/api/update/neustart")
    assert r.status_code == 400 and "geht nicht" in r.json["error"]
