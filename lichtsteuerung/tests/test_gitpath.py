"""Mitgeliefertes Git (Windows-Installer) wird gefunden, ein installiertes hat Vorrang."""

import os
import shutil
import stat

from lichtsteuerung import gitpath


def _fake_git(base):
    d = base / "git" / "cmd"
    d.mkdir(parents=True)
    exe = d / "git"
    exe.write_text("#!/bin/sh\necho git version 2.0\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return d


def test_bundled_git_goes_on_path(tmp_path, monkeypatch):
    repo = tmp_path / "proberaum"
    repo.mkdir()
    d = _fake_git(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path / "leer"))
    assert gitpath.bundled_git_dir(repo) == d
    assert gitpath.ensure_git_on_path(repo) == shutil.which("git")
    assert os.environ["PATH"].split(os.pathsep)[0] == str(d)


def test_installed_git_wins_and_nothing_without_bundle(tmp_path, monkeypatch):
    repo = tmp_path / "proberaum"
    repo.mkdir()
    real = shutil.which("git")
    if real:
        _fake_git(tmp_path)
        assert gitpath.ensure_git_on_path(repo) == real
    monkeypatch.setenv("PATH", str(tmp_path / "leer"))
    other = tmp_path / "anders" / "proberaum"
    other.mkdir(parents=True)
    assert gitpath.bundled_git_dir(other) is None and gitpath.ensure_git_on_path(other) is None
