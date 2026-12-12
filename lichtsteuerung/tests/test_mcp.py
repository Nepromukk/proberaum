"""MCP-Server für Claude Desktop: Protokoll, Werkzeuge gegen die echte App, Einrichtung."""

import io
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from lichtsteuerung import __version__
from lichtsteuerung.app import create_app
from lichtsteuerung.core import Core
from lichtsteuerung.mcp_server import TOOLS, Server, install_config, serve_stdio, server_entry

ROOT = Path(__file__).resolve().parents[1]
FX = {"name": "Claude-Glut", "description": "Test", "tags": ["test"],
      "layers": [{"generator": "gradient", "colors": ["#ff3300", "#550000"]}],
      "mods": [{"param": "brightness", "source": "bass", "amount": 0.5}]}


@pytest.fixture
def app_client(tmp_path):
    core = Core(tmp_path / "daten")
    app, _ = create_app(core)
    return core, app.test_client()


def flask_transport(client):
    def call(method, path, body=None):
        r = client.open(path, method=method, json=body)
        return r.status_code, (r.get_json(silent=True) if r.data else None)
    return call


def rpc(server, method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return server.handle(msg)


def tool(server, name, **args):
    res = rpc(server, "tools/call", {"name": name, "arguments": args})["result"]
    text = res["content"][0]["text"]
    if res["isError"]:
        return None, text
    try:
        return json.loads(text), None
    except ValueError:
        return text, None


def test_handshake_and_tool_list(app_client):
    _, client = app_client
    s = Server(flask_transport(client))
    init = rpc(s, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "claude-ai", "version": "1"}})["result"]
    assert init["protocolVersion"] == "2025-06-18"
    assert init["serverInfo"]["version"] == __version__
    assert "tools" in init["capabilities"]
    # unbekannte Revision: unsere vorgeschlagen
    assert rpc(s, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == "2025-06-18"
    assert s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert rpc(s, "ping")["result"] == {}
    names = {t["name"] for t in rpc(s, "tools/list")["result"]["tools"]}
    assert {"effekte_auflisten", "effekt_anlegen", "playlist_anlegen", "song_log"} <= names
    # Nichts zum Löschen oder Live-Schalten
    assert not any(w in n for n in names for w in ("loesch", "lösch", "delete", "live"))
    for t in TOOLS:
        assert t["inputSchema"]["type"] == "object" and t["description"]
    # Neuere Clients fragen zuerst server/discover: „gibt es nicht“ lässt sie auf initialize zurückfallen
    assert rpc(s, "server/discover", {})["error"]["code"] == -32601
    assert rpc(s, "tools/call", {"name": "gibt-es-nicht", "arguments": {}})["result"]["isError"]


def test_read_create_and_change_effects(app_client):
    core, client = app_client
    s = Server(flask_transport(client))
    status, err = tool(s, "status")
    assert err is None and status["laeuft"] and status["effekte"] > 10
    listing, _ = tool(s, "effekte_auflisten", nur_musik=True)
    assert listing["anzahl"] > 0 and all(e["musik"] for e in listing["effekte"])
    fmt, _ = tool(s, "effekt_format", wunsch="rote Glut")
    assert isinstance(fmt, str) and "layers" in fmt and "rote Glut" in fmt

    checked, _ = tool(s, "effekt_pruefen", effekt={**FX, "mods": [{"param": "brightness", "source": "gibtsnicht", "amount": 0.5}]})
    assert any("gibtsnicht" in h for h in checked["hinweise"])
    assert not any(e["name"] == "Claude-Glut" for e in core.effects.list())   # prüfen speichert nichts

    made, err = tool(s, "effekt_anlegen", effekt=FX)
    assert err is None
    key = made["angelegt"]
    got, _ = tool(s, "effekt_lesen", id=key)
    assert got["effect"]["name"] == "Claude-Glut"
    changed, err = tool(s, "effekt_aendern", id=key, effekt={**FX, "name": "Claude-Glut 2"})
    assert err is None and core.effects.get(key).name == "Claude-Glut 2"

    _, err = tool(s, "effekt_anlegen", effekt={"name": "kaputt", "layers": [{"generator": "nix"}]})
    assert err   # Fehler kommt als Text zurück, nicht als Absturz
    _, err = tool(s, "effekt_lesen", id="gibt-es-nicht")
    assert err


def test_playlist_create_and_change(app_client):
    core, client = app_client
    s = Server(flask_transport(client))
    fmt, _ = tool(s, "playlist_format", wunsch="Neurofunk-Abend")
    assert "Neurofunk-Abend" in fmt and "playlist" in fmt
    existing = core.effects.list()[0]["id"]
    answer = {"playlist": {"name": "Claude Test", "genre": "neurofunk", "entries": [
                  {"effect": existing, "advance": "manual"},
                  {"effect": "neu-glut", "advance": "manual"}]},
              "effects": [{"key": "neu-glut", "effect": FX}]}
    made, err = tool(s, "playlist_anlegen", antwort=answer)
    assert err is None, err
    assert made["neue_effekte"]
    listing, _ = tool(s, "playlists_auflisten")
    entry = next(p for p in listing["playlists"] if p["id"] == made["angelegt"])
    assert entry["name"] == "Claude Test" and entry["eintraege"] == 2 and entry["origin"] == "ai"
    pl, _ = tool(s, "playlist_lesen", id=made["angelegt"])
    pl["name"] = "Claude Test 2"
    _, err = tool(s, "playlist_aendern", id=made["angelegt"], playlist=pl)
    assert err is None
    assert core.playlists.get(made["angelegt"]).name == "Claude Test 2"
    profiles, _ = tool(s, "soundprofile")
    assert profiles["profile"] and profiles["aktuelle_baender"][0]["id"] == "bass"
    files, err = tool(s, "song_dateien")
    assert err is None and files == []


def test_stdio_loop_and_offline_message():
    """Echte Zeilen über stdin/stdout, Lichtsteuerung läuft nicht: verständliche Meldung statt Absturz."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "status", "arguments": {}}}]
    inp = io.BytesIO(("\r\n".join(json.dumps(x) for x in lines) + "\nkein json\n").encode())
    out = io.BytesIO()
    serve_stdio(port, inp, out)
    replies = [json.loads(x) for x in out.getvalue().decode().splitlines()]
    assert [r.get("id") for r in replies] == [1, 2, None]
    assert replies[0]["result"]["protocolVersion"] == "2025-11-25"
    assert replies[1]["result"]["isError"] and "start-windows.bat" in replies[1]["result"]["content"][0]["text"]
    assert replies[2]["error"]["code"] == -32700


def test_command_line_speaks_only_protocol_on_stdout():
    msg = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list"}) + "\n"
    p = subprocess.run([sys.executable, "-m", "lichtsteuerung", "mcp", "--port", "9"], input=msg.encode(),
                       capture_output=True, cwd=ROOT, timeout=60)
    assert p.returncode == 0, p.stderr.decode()
    reply = json.loads(p.stdout.decode().strip())
    assert reply["id"] == 7 and len(reply["result"]["tools"]) == len(TOOLS)


def test_install_config_keeps_other_servers(tmp_path):
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    path, backup = install_config(8080, cfg, python="C:/py/python.exe")
    assert backup is None
    data = json.loads(cfg.read_text(encoding="utf-8"))
    entry = data["mcpServers"]["lichtsteuerung"]
    assert entry["command"] == "C:/py/python.exe"
    assert entry["args"] == ["-m", "lichtsteuerung", "mcp", "--port", "8080"]
    assert Path(entry["env"]["PYTHONPATH"]) == ROOT

    cfg.write_text(json.dumps({"mcpServers": {"anderer": {"command": "x"}}, "theme": "dark"}), encoding="utf-8")
    _, backup = install_config(8081, cfg)
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["theme"] == "dark" and data["mcpServers"]["anderer"] == {"command": "x"}
    assert data["mcpServers"]["lichtsteuerung"]["args"][-1] == "8081"
    assert json.loads(backup.read_text(encoding="utf-8"))["mcpServers"] == {"anderer": {"command": "x"}}

    cfg.write_text("{kaputt", encoding="utf-8")
    with pytest.raises(ValueError):
        install_config(8080, cfg)
    assert cfg.read_text(encoding="utf-8") == "{kaputt"     # nichts überschrieben
    assert server_entry(8080)["env"]["PYTHONIOENCODING"] == "utf-8"
