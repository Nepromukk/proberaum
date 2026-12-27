"""Start als Dienst: erzeugte Dateien für Linux und Windows, Beenden nur lokal."""

import subprocess
from pathlib import Path

import pytest

from lichtsteuerung import service


def test_systemd_unit(tmp_path):
    unit = service.systemd_unit(tmp_path / "daten", 8090, tmp_path / "daten/logs/l.log")
    assert "Restart=on-failure\n" in unit and "WantedBy=default.target" in unit   # nach „Beenden“ (Code 0) bleibt es aus
    assert f"--data {tmp_path / 'daten'}" in unit and "--port 8090" in unit and "-m lichtsteuerung serve" in unit


@pytest.fixture
def old_unit(tmp_path, monkeypatch):
    """Rechner mit Linux und einem Autostart von vor v0.58.1. Rückgabe: Dienstdatei, Aufrufe von systemctl."""
    calls = []
    monkeypatch.setattr(service.sys, "platform", "linux")
    monkeypatch.setattr(service.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(service.subprocess, "run", lambda cmd, **_: calls.append(cmd))
    path = service.systemd_unit_path()
    path.parent.mkdir(parents=True)
    unit = service.systemd_unit(tmp_path / "daten", 8090, tmp_path / "l.log").replace("on-failure", "always")
    path.write_text(unit + "# eigene Zeile: Restart=always\n", encoding="utf-8")
    return path, calls


def test_old_unit_is_fixed_once_at_start(old_unit):
    path, calls = old_unit
    before = path.read_text(encoding="utf-8")
    assert service.fix_old_unit()
    assert path.read_text(encoding="utf-8") == before.replace("\nRestart=always\n", "\nRestart=on-failure\n")
    assert calls == [["systemctl", "--user", "daemon-reload"]]   # sonst gälte es erst ab der nächsten Anmeldung
    assert not service.fix_old_unit() and len(calls) == 1


def test_fixing_the_unit_never_stops_the_start(old_unit, monkeypatch):
    path, _ = old_unit

    def broken(*_, **__):
        raise subprocess.TimeoutExpired("systemctl", 10)
    monkeypatch.setattr(service.subprocess, "run", broken)
    assert not service.fix_old_unit()
    path.unlink()
    assert not service.fix_old_unit()   # ohne Autostart


def test_windows_script_quotes_paths_with_spaces(tmp_path):
    data = Path("C:/Users/Jan Test/proberaum/lichtsteuerung/daten")
    vbs = service.windows_script(data, None, data / "logs" / "l.log")
    assert "sh.Run" in vbs and ", 0, True" in vbs          # unsichtbar, wartet, startet neu
    assert f'""{data}""' in vbs                        # Windows schreibt den Pfad mit Backslash
    assert "WScript.Sleep 3000" in vbs and "stopFile" in vbs


def test_shutdown_only_local(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core

    core = Core(tmp_path / "d", use_git=False)
    app, _ = create_app(core)
    called = []
    app.config["SHUTDOWN"] = lambda: called.append(1)
    c = app.test_client()
    assert c.post("/api/shutdown", environ_base={"REMOTE_ADDR": "192.168.1.50"}).status_code == 403
    assert c.post("/api/shutdown", environ_base={"REMOTE_ADDR": "127.0.0.1"}).status_code == 200
    assert called == [1]


def test_gitignore_gets_new_entries(tmp_path):
    from lichtsteuerung.datastore import DataStore
    d = tmp_path / "d"
    d.mkdir()
    (d / ".gitignore").write_text("runtime.json\n")
    DataStore(d)
    text = (d / ".gitignore").read_text()
    assert "logs/" in text and "recordings/" in text and text.count("runtime.json") == 1


def test_restart_button_stops_and_lets_autostart_restart(tmp_path):
    from lichtsteuerung.app import create_app
    from lichtsteuerung.core import Core

    core = Core(tmp_path / "d", use_git=False)
    app, _ = create_app(core)
    called = []
    app.config["SHUTDOWN"] = lambda: called.append(1)
    stop = core.store.path / "logs" / "STOP"
    stop.parent.mkdir(parents=True, exist_ok=True)
    stop.touch()   # übrig geblieben: der Autostart-Wächter würde sonst aufhören statt neu zu starten
    r = app.test_client().post("/api/restart")
    assert r.status_code == 200 and r.json["started"]
    assert app.config["RESTART"] and not core.push_on_exit and not stop.exists()
    import time
    end = time.monotonic() + 2
    while not called and time.monotonic() < end:
        time.sleep(0.05)
    assert called == [1]


def test_restart_exit_code_or_self_exec(monkeypatch):
    import argparse
    import os
    import sys

    from lichtsteuerung import __main__ as m

    # Autostart (immer mit --log-file) und Windows (start-windows.bat): Code 3, die starten neu
    assert m._restart(argparse.Namespace(log_file="x.log")) == m.RESTART_EXIT == 3
    monkeypatch.setattr(m.os, "name", "nt")
    assert m._restart(argparse.Namespace(log_file=None)) == 3
    # Linux/macOS im Terminal: selbst neu starten, gleicher Aufruf
    monkeypatch.setattr(m.os, "name", "posix")
    calls = []
    monkeypatch.setattr(m.os, "execv", lambda exe, argv: calls.append((exe, argv)))
    monkeypatch.setattr(sys, "argv", ["/x/__main__.py", "serve", "--port", "8081"])
    m._restart(argparse.Namespace(log_file=None))
    assert calls == [(sys.executable, [sys.executable, "-m", "lichtsteuerung", "serve", "--port", "8081"])]


def test_server_starts_without_asking_for_the_host_name(monkeypatch):
    """Die Frage nach dem vollen Rechnernamen dauert unter macOS und ohne DNS lange, das Licht bliebe so lange aus."""
    import socket
    import threading
    import urllib.request

    from flask import Flask

    from lichtsteuerung.__main__ import _make_server

    def ask(*_):
        raise AssertionError("fragt nach dem Rechnernamen")
    monkeypatch.setattr(socket, "getfqdn", ask)
    app = Flask("probe")
    app.add_url_rule("/", view_func=lambda: "da")
    server = _make_server("127.0.0.1", 0, app)
    assert server.multithread and server.port > 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        assert opener.open(f"http://127.0.0.1:{server.port}/", timeout=5).read() == b"da"
    finally:
        server.shutdown()
