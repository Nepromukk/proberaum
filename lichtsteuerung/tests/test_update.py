"""Update-Knopf: GitHub-Stand prüfen und update-windows.bat starten."""
import shutil
import subprocess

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
    upd = Updater(laptop, windows=False)
    assert "nur unter Windows" in upd.check(force=True)["hint"]
    with pytest.raises(RuntimeError, match="nur unter Windows"):
        upd.start(8080)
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
    assert c.get("/api/update?force=1").json["behind"] == 2
    assert c.post("/api/update").json == {"ok": True, "port": 8085} and fake.port == 8085
    fake.fail = True
    r = c.post("/api/update")
    assert r.status_code == 400 and "geht nicht" in r.json["error"]
