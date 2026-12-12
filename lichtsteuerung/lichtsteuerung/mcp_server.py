"""KI über Claude Desktop: kleiner MCP-Server (Model Context Protocol) für die Lichtsteuerung.

Claude Desktop startet ihn selbst (`python -m lichtsteuerung mcp`) und spricht mit ihm über
stdin/stdout (JSON-RPC, eine Nachricht pro Zeile). Der Server redet seinerseits per HTTP mit
der laufenden Lichtsteuerung auf diesem Rechner (127.0.0.1, ohne PIN wie jeder lokale Aufruf).

Was Claude darf: Effekte, Presets, Playlists, Band-Profile und Song-Logs lesen, das Effekt- und
Playlist-Format nachschlagen, Effekte und Playlists anlegen und ändern.
Was Claude nicht darf: löschen, live schalten, Geräte oder Einstellungen ändern. Dafür gibt es
hier schlicht keine Werkzeuge. Live entscheidet weiter nur das Programm.

Absichtlich nur Standardbibliothek: keine zusätzlichen Pakete, nichts kann beim Update brechen.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from . import __version__

log = logging.getLogger(__name__)

SERVER_NAME = "lichtsteuerung"
# Revisionen mit initialize-Handshake (Claude Desktop nutzt ihn bei lokalen Servern über stdio)
PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
DEFAULT_PROTOCOL = "2025-06-18"
TIMEOUT_S = 60.0
MAX_TEXT = 200_000     # Antworten an Claude kappen, damit eine riesige Bibliothek nicht alles sprengt

# Transport zur Lichtsteuerung: (Methode, Pfad, JSON-Body oder None) -> (HTTP-Status, Antwort)
Transport = Callable[[str, str, Any], tuple[int, Any]]

INSTRUCTIONS = (
    "Werkzeuge für Jans Lichtsteuerung (WLED-Röhren im Proberaum, Dungeon-Theme, viel Neurofunk/DnB). "
    "Vor dem Bauen eines Effekts `effekt_format` lesen, vor einer Playlist `playlist_format`. "
    "Neue Effekte erst mit `effekt_pruefen` testen, dann anlegen. Bestehende Effekte nur ändern, wenn Jan "
    "es ausdrücklich will, sonst lieber als neuen Effekt anlegen. Löschen und live schalten geht hier nicht; "
    "Jan schaltet selbst im Programm. Antworte Jan auf Deutsch in Alltagssprache."
)


class ToolError(Exception):
    """Fehler, den Claude als Werkzeug-Ergebnis (isError) zu sehen bekommt."""


# ---------- HTTP zur laufenden Lichtsteuerung ----------

def http_transport(port: int, host: str = "127.0.0.1") -> Transport:
    base = f"http://{host}:{port}"
    # Kein Proxy für den eigenen Rechner (Firmen-Proxys in den Umgebungsvariablen ignorieren)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with opener.open(req, timeout=TIMEOUT_S) as r:
                raw = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            raw, status = e.read(), e.code
        except (urllib.error.URLError, OSError) as e:
            raise ToolError(f"Die Lichtsteuerung antwortet nicht auf {base} ({getattr(e, 'reason', e)}). "
                            "Läuft das Programm? Jan muss es starten (start-windows.bat).") from None
        if not raw:
            return status, None
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError:
            return status, {"error": raw.decode("utf-8", "replace")[:500]}

    return call


# ---------- Werkzeuge ----------

def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        out["required"] = required
    return out


_STR = {"type": "string"}
_EFFECT = {"type": "object", "description": "Effekt als JSON-Objekt im Format aus `effekt_format`"}

TOOLS: list[dict[str, Any]] = [
    {"name": "status",
     "description": "Prüft, ob die Lichtsteuerung läuft, und nennt Version und Umfang der Bibliothek.",
     "inputSchema": _obj({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "effekte_auflisten",
     "description": "Alle Effekte der Bibliothek kurz: ID, Name, Beschreibung, Schlagwörter, genutzte Frequenzbänder "
                    "und Rollen, Presets. Optional gefiltert.",
     "inputSchema": _obj({"suche": {**_STR, "description": "Teil von Name, Beschreibung oder Schlagwort"},
                          "nur_musik": {"type": "boolean", "description": "nur Effekte, die auf Musik reagieren"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "effekt_lesen",
     "description": "Einen Effekt vollständig als JSON lesen, optional in der Fassung eines Presets.",
     "inputSchema": _obj({"id": {**_STR, "description": "Effekt-ID aus effekte_auflisten"},
                          "preset": {**_STR, "description": "Preset-ID (optional)"}}, ["id"]),
     "annotations": {"readOnlyHint": True}},
    {"name": "effekt_format",
     "description": "Anleitung zum Effekt-Format: Ebenen-Arten, Felder, Modulation, Frequenzbänder dieses Raums, "
                    "Geräte und Beispiele. Vor dem Bauen oder Ändern eines Effekts lesen.",
     "inputSchema": _obj({"wunsch": {**_STR, "description": "was der Effekt tun soll (optional, landet im Text)"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "effekt_pruefen",
     "description": "Effekt prüfen, ohne zu speichern. Liefert die bereinigte Fassung und Hinweise "
                    "(z. B. unbekannte Frequenzbänder).",
     "inputSchema": _obj({"effekt": _EFFECT}, ["effekt"]),
     "annotations": {"readOnlyHint": True}},
    {"name": "effekt_anlegen",
     "description": "Neuen Effekt in der Bibliothek speichern. Er erscheint sofort im Editor, läuft aber nicht live.",
     "inputSchema": _obj({"effekt": _EFFECT}, ["effekt"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False}},
    {"name": "effekt_aendern",
     "description": "Bestehenden Effekt überschreiben (ganzes Effekt-JSON). Nur wenn Jan das ausdrücklich will; "
                    "die alte Fassung bleibt in der Git-Historie des Datenordners.",
     "inputSchema": _obj({"id": _STR, "effekt": _EFFECT}, ["id", "effekt"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True}},
    {"name": "playlists_auflisten",
     "description": "Alle Playlists kurz: ID, Name, Genre, Ersteller, Tags, Zahl der Einträge.",
     "inputSchema": _obj({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "playlist_lesen",
     "description": "Eine Playlist vollständig als JSON lesen.",
     "inputSchema": _obj({"id": _STR}, ["id"]),
     "annotations": {"readOnlyHint": True}},
    {"name": "playlist_format",
     "description": "Anleitung zum Playlist-Format mit Effektbibliothek, Genres, Song-Abschnitten, Übergängen und "
                    "Antwortformat. Mit `song` (Dateiname aus song_dateien) ist das Song-Log dabei. "
                    "Vor dem Bauen einer Playlist lesen.",
     "inputSchema": _obj({"wunsch": {**_STR, "description": "was die Playlist können soll (optional)"},
                          "song": {**_STR, "description": "Dateiname eines analysierten Songs (optional)"},
                          "effekte": {"type": "array", "items": _STR,
                                      "description": "nur diese Effekt-IDs mitschicken (optional, Standard alle)"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "playlist_anlegen",
     "description": "Neue Playlist speichern, im Antwortformat aus playlist_format: {\"playlist\": {...}, "
                    "\"effects\": [{\"key\", \"effect\"}]}. Neue Effekte landen im Ordner „KI · <Name>“. "
                    "Verweise werden geprüft, Hinweise kommen zurück. Läuft nicht live.",
     "inputSchema": _obj({"antwort": {"type": "object", "description": "Objekt mit playlist und optional effects"},
                          "song": {**_STR, "description": "Für diesen Song gebaut (Dateiname, optional)"}},
                         ["antwort"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False}},
    {"name": "playlist_aendern",
     "description": "Bestehende Playlist überschreiben (ganzes Playlist-JSON, wie playlist_lesen es liefert). "
                    "Nur wenn Jan das ausdrücklich will.",
     "inputSchema": _obj({"id": _STR, "playlist": {"type": "object"}}, ["id", "playlist"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True}},
    {"name": "soundprofile",
     "description": "Band-Profile (Frequenzbänder je Musikrichtung) und welche Bänder gerade eingestellt sind.",
     "inputSchema": _obj({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "song_dateien",
     "description": "Aufnahmen und Songs im Programm (Dateiname, Länge, BPM, Drops), neueste zuerst.",
     "inputSchema": _obj({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "song_log",
     "description": "Song analysieren und das Song-Log lesen: Pegel pro Takt, Aufbau (Intro, Build-up, Drop …), BPM. "
                    "Die erste Analyse einer Datei dauert etwas.",
     "inputSchema": _obj({"datei": {**_STR, "description": "Dateiname aus song_dateien"}}, ["datei"]),
     "annotations": {"readOnlyHint": True}},
]
TOOL_NAMES = {t["name"] for t in TOOLS}
# Zur Sicherheit: kein Werkzeug darf so heißen, als würde es löschen oder live schalten
assert not any(w in n for n in TOOL_NAMES for w in ("loeschen", "löschen", "delete", "live", "aktivieren"))


def _q(s: str) -> str:
    return urllib.parse.quote(str(s), safe="")


def _need(args: dict[str, Any], key: str, kind: type = str) -> Any:
    v = args.get(key)
    if not isinstance(v, kind) or (kind is str and not v.strip()):
        raise ToolError(f"„{key}“ fehlt")
    return v.strip() if kind is str else v


class Tools:
    def __init__(self, http: Transport):
        self.http = http

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        status, data = self.http(method, path, body)
        if status >= 400:
            msg = data.get("error") if isinstance(data, dict) else None
            if status == 401:
                msg = "Die Lichtsteuerung verlangt eine PIN. Der MCP-Server muss auf demselben Rechner laufen."
            raise ToolError(msg or f"Fehler {status}")
        return data

    def run(self, name: str, args: dict[str, Any]) -> Any:
        if name not in TOOL_NAMES:
            raise ToolError(f"Werkzeug „{name}“ gibt es nicht")
        return getattr(self, "t_" + name)(args)

    # --- lesen ---

    def t_status(self, _a):
        version = self._call("GET", "/api/version")
        fx = self._call("GET", "/api/effects")
        pls = self._call("GET", "/api/playlists")
        return {"laeuft": True, "version": version, "effekte": len(fx.get("effects", [])),
                "playlists": len(pls.get("playlists", [])), "mcp_server": __version__}

    def t_effekte_auflisten(self, a):
        fx = self._call("GET", "/api/effects").get("effects", [])
        q = str(a.get("suche") or "").strip().lower()
        out = []
        for e in fx:
            if a.get("nur_musik") and not e.get("audio"):
                continue
            hay = " ".join([e.get("name", ""), e.get("description", ""), *e.get("tags", [])]).lower()
            if q and q not in hay and q not in e.get("id", ""):
                continue
            out.append({"id": e["id"], "name": e.get("name"), "beschreibung": e.get("description", ""),
                        "tags": e.get("tags", []), "ebenen": e.get("layers"), "musik": e.get("audio"),
                        "baender": e.get("bands", []), "rollen": e.get("roles", []),
                        "presets": [{"id": p["id"], "name": p["name"]} for p in e.get("presets", [])]})
        return {"anzahl": len(out), "effekte": out}

    def t_effekt_lesen(self, a):
        key = _need(a, "id")
        if a.get("preset"):
            return self._call("GET", f"/api/effects/{_q(key)}/presets/{_q(a['preset'])}")
        return self._call("GET", f"/api/effects/{_q(key)}")

    def t_effekt_format(self, a):
        text = self._call("POST", "/api/effects/prompt", {"wish": str(a.get("wunsch") or "")})["text"]
        return ("[Über Claude Desktop: den fertigen Effekt nicht als Text ausgeben, sondern mit effekt_pruefen "
                "testen und mit effekt_anlegen speichern.]\n\n" + text)

    def t_playlists_auflisten(self, _a):
        pls = self._call("GET", "/api/playlists").get("playlists", [])
        return {"anzahl": len(pls), "playlists": [
            {**{k: p.get(k) for k in ("id", "name", "genre", "origin", "tags", "song") if k in p},
             "eintraege": len(p.get("entries") or [])} for p in pls]}

    def t_playlist_lesen(self, a):
        key = _need(a, "id")
        for p in self._call("GET", "/api/playlists").get("playlists", []):
            if p.get("id") == key:
                return p
        raise ToolError(f"Playlist „{key}“ gibt es nicht")

    def t_playlist_format(self, a):
        body: dict[str, Any] = {"wish": str(a.get("wunsch") or ""), "song": str(a.get("song") or "")}
        if isinstance(a.get("effekte"), list):
            body["effects"] = [str(x) for x in a["effekte"]]
        text = self._call("POST", "/api/playlists/prompt", body)["text"]
        return ("[Über Claude Desktop: die fertige Antwort (playlist und effects) nicht als Text ausgeben, sondern "
                "als Objekt an playlist_anlegen geben" + (f", mit song=\"{body['song']}\"" if body["song"] else "")
                + ".]\n\n" + text)

    def t_soundprofile(self, _a):
        profiles = self._call("GET", "/api/audio/profiles").get("items", [])
        audio = (self._call("GET", "/api/state").get("settings") or {}).get("audio") or {}
        bands = [{k: b.get(k) for k in ("id", "name", "lo_hz", "hi_hz") if k in b} for b in audio.get("bands", [])]
        return {"profile": profiles, "aktuelle_baender": bands}

    def t_song_dateien(self, _a):
        return self._call("GET", "/api/audio/files")

    def t_song_log(self, a):
        res = self._call("POST", f"/api/audio/files/{_q(_need(a, 'datei'))}/song", {})
        return res.get("text") or res

    # --- prüfen und schreiben ---

    def t_effekt_pruefen(self, a):
        res = self._call("POST", "/api/effects/import", {"text": json.dumps(_need(a, "effekt", dict))})
        return {"ok": True, "effekt": res.get("effect"), "hinweise": res.get("warnings", [])}

    def t_effekt_anlegen(self, a):
        eff = _need(a, "effekt", dict)
        res = self._call("POST", "/api/effects", {"effect": eff})
        return {"angelegt": res.get("id"), "name": res.get("effect", {}).get("name"),
                "hinweis": "Steht in der Effektbibliothek. Live schaltet Jan selbst."}

    def t_effekt_aendern(self, a):
        key = _need(a, "id")
        res = self._call("PUT", f"/api/effects/{_q(key)}", {"effect": _need(a, "effekt", dict)})
        return {"geaendert": res.get("id"), "hinweise": res.get("warnings", [])}

    def t_playlist_anlegen(self, a):
        answer = _need(a, "antwort", dict)
        preview = self._call("POST", "/api/playlists/import", {"text": json.dumps(answer)})
        if a.get("song"):
            preview["playlist"]["song"] = str(a["song"])[:120]
        res = self._call("POST", "/api/playlists/accept",
                         {"playlist": preview["playlist"], "effects": preview.get("effects", [])})
        return {"angelegt": res.get("id"), "neue_effekte": res.get("effects", []),
                "hinweise": preview.get("warnings", []),
                "hinweis": "Steht unter Playlists (Ersteller KI). Starten tut Jan selbst."}

    def t_playlist_aendern(self, a):
        key = _need(a, "id")
        pl = dict(_need(a, "playlist", dict))
        pl.pop("id", None)
        res = self._call("PUT", f"/api/playlists/{_q(key)}", {"playlist": pl})
        return {"geaendert": res.get("id")}


# ---------- JSON-RPC über stdio ----------

def _text(value: Any) -> str:
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return s if len(s) <= MAX_TEXT else s[:MAX_TEXT] + "\n… (gekürzt)"


class Server:
    def __init__(self, http: Transport):
        self.tools = Tools(http)

    def handle(self, msg: Any) -> dict[str, Any] | None:
        """Eine eingehende Nachricht verarbeiten. Liefert die Antwort oder None (Benachrichtigung)."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and "id" in msg and "method" not in msg:
                return None        # Antwort des Clients auf etwas, das wir nie fragen
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Ungültige Anfrage")
        method, mid = msg["method"], msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if "id" not in msg:
            return None            # notifications/initialized, notifications/cancelled …
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                return _ok(mid, {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else DEFAULT_PROTOCOL,
                                 "capabilities": {"tools": {"listChanged": False}},
                                 "serverInfo": {"name": SERVER_NAME, "title": "Lichtsteuerung",
                                                "version": __version__},
                                 "instructions": INSTRUCTIONS})
            if method == "ping":
                return _ok(mid, {})
            if method == "tools/list":
                return _ok(mid, {"tools": TOOLS})
            if method == "tools/call":
                return _ok(mid, self._call_tool(params))
            if method in ("resources/list", "prompts/list"):
                return _ok(mid, {method.split("/")[0]: []})
            return _error(mid, -32601, f"Methode {method} gibt es nicht")
        except Exception as e:   # nie abstürzen: Claude Desktop würde den Server sonst als kaputt melden
            log.exception("Fehler bei %s", method)
            return _error(mid, -32603, f"Interner Fehler: {e}")

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            result = self.tools.run(str(name), args)
        except ToolError as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        return {"content": [{"type": "text", "text": _text(result)}], "isError": False}


def _ok(mid: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve_stdio(port: int, stdin=None, stdout=None) -> int:
    """Hauptschleife: eine JSON-Nachricht pro Zeile lesen, Antwort als eine Zeile schreiben.
    stdout gehört allein dem Protokoll, alle Meldungen gehen nach stderr."""
    inp = stdin or sys.stdin.buffer
    out = stdout or sys.stdout.buffer
    server = Server(http_transport(port))
    log.info("MCP-Server für die Lichtsteuerung auf Port %d bereit", port)
    for raw in inp:
        line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else str(raw).strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply: Any = _error(None, -32700, "Kein gültiges JSON")
        else:
            if isinstance(msg, list):       # Stapel (ältere Revisionen)
                reply = [r for r in (server.handle(m) for m in msg) if r is not None] or None
            else:
                reply = server.handle(msg)
        if reply is not None:
            out.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()
    return 0


# ---------- Einrichtung in Claude Desktop ----------

def package_root() -> Path:
    """Ordner, in dem das Paket `lichtsteuerung` liegt (proberaum/lichtsteuerung)."""
    return Path(__file__).resolve().parent.parent


def server_entry(port: int, python: str | None = None) -> dict[str, Any]:
    return {"command": python or sys.executable,
            "args": ["-m", "lichtsteuerung", "mcp", "--port", str(port)],
            "env": {"PYTHONPATH": str(package_root()), "PYTHONIOENCODING": "utf-8"}}


def config_path() -> Path:
    """Konfigurationsdatei von Claude Desktop (Windows: %APPDATA%\\Claude, Mac: Application Support)."""
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "Claude" / "claude_desktop_config.json"


def install_config(port: int, path: Path | None = None, python: str | None = None) -> tuple[Path, Path | None]:
    """Eintrag „lichtsteuerung“ in die Konfiguration von Claude Desktop schreiben.
    Andere Einträge bleiben, die alte Datei wird vorher als .bak gesichert. Liefert (Datei, Sicherung)."""
    path = path or config_path()
    data: dict[str, Any] = {}
    backup = None
    if path.exists():
        text = path.read_text(encoding="utf-8")
        try:
            data = json.loads(text) if text.strip() else {}
        except ValueError as e:
            raise ValueError(f"{path} ist kein gültiges JSON, bitte von Hand prüfen ({e})") from None
        if not isinstance(data, dict):
            raise ValueError(f"{path} hat ein unerwartetes Format, bitte von Hand prüfen")
        backup = path.with_suffix(".json.bak")
        backup.write_text(text, encoding="utf-8")
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
    servers[SERVER_NAME] = server_entry(port, python)
    data["mcpServers"] = servers
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path, backup


def setup_text(port: int) -> str:
    snippet = json.dumps({"mcpServers": {SERVER_NAME: server_entry(port)}}, indent=2, ensure_ascii=False)
    return ("Eintrag für Claude Desktop (Einstellungen → Entwickler → Konfiguration bearbeiten):\n\n"
            f"{snippet}\n\nDatei: {config_path()}\n")
