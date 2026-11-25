"""Start als Dienst: erzeugte Dateien für Linux und Windows, Beenden nur lokal."""

from pathlib import Path

from lichtsteuerung import service


def test_systemd_unit(tmp_path):
    unit = service.systemd_unit(tmp_path / "daten", 8090, tmp_path / "daten/logs/l.log")
    assert "Restart=always" in unit and "WantedBy=default.target" in unit
    assert f"--data {tmp_path / 'daten'}" in unit and "--port 8090" in unit and "-m lichtsteuerung serve" in unit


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
