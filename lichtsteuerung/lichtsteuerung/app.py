"""Web-Backend: REST-API, WebSocket und Auslieferung der Oberfläche."""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from datetime import timedelta

from flask import Flask, Response, jsonify, redirect, request, send_from_directory, session
from flask_sock import Sock

from .access import LOCAL_ADDRS, PinError
from .actions import ActionError
from .audio.engine import AudioError
from . import changelog
from . import exporter
from . import handy
from . import hilfe
from . import importer
from . import party
from . import version as app_version
from .core import ConfigError, Core, NotFound
from .effects import folders as fx_folders
from .library import NotInLibrary
from .playlists import DETECTION_LABELS, GENRES, KIND_LABELS, ORIGIN_LABELS, SEGMENT_KINDS
from .updater import Updater

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"

# Ohne PIN erlaubt: alles, was die Live-Ansicht braucht
LIVE_ACTIONS = frozenset({
    "master.set", "blackout.set", "blackout.toggle",
    "tempo.tap", "tempo.auto", "tempo.set", "fader.set",
    "live.flash", "live.strobe", "live.freeze", "live.freeze_toggle", "live.hold_groups",
    "group.set", "group.toggle", "live.effect", "live.effect_toggle", "live.stop",
    "room.set", "room.toggle",
    "playlist.start", "playlist.next", "playlist.prev", "playlist.goto", "playlist.stop",
    "playlist.restart_song", "playlist.skip_segment",
})
OPEN_PATHS = frozenset({"/live", "/api/live", "/api/live/panel", "/api/pin", "/api/pin/login", "/api/help", "/ws",
                        "/api/messages/report"})   # melden darf auch die Live-Ansicht, lesen nur der Editor


class Hub:
    """Verbundene Browser: Vorschau-Bilder und Status per WebSocket verteilen."""

    STATUS_INTERVAL = 0.25

    def __init__(self, core: Core):
        self.core = core
        self._clients: dict[Any, threading.Lock] = {}
        self._no_frames: set[Any] = set()   # Clients ohne Vorschaubilder (Live-Ansicht)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="ws-hub", daemon=True)
        core.on_change(self._on_change)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def add(self, ws) -> None:
        with self._lock:
            self._clients[ws] = threading.Lock()

    def remove(self, ws) -> None:
        with self._lock:
            self._clients.pop(ws, None)
            self._no_frames.discard(ws)

    def want_frames(self, ws, on: bool) -> None:
        with self._lock:
            (self._no_frames.discard if on else self._no_frames.add)(ws)

    def send(self, ws, msg: dict[str, Any]) -> None:
        with self._lock:
            lock = self._clients.get(ws)
        if lock is None:
            return
        try:
            with lock:
                ws.send(json.dumps(msg, separators=(",", ":")))
        except Exception:
            self.remove(ws)

    def broadcast(self, msg: dict[str, Any], frames: bool = False) -> None:
        with self._lock:
            clients = [c for c in self._clients if not (frames and c in self._no_frames)]
        for ws in clients:
            self.send(ws, msg)

    def _on_change(self, what: str) -> None:
        if what in ("config", "effects", "playlists"):
            self.broadcast({"t": what})

    def _run(self) -> None:
        last_status = 0.0
        while not self._stop.is_set():
            period = 1.0 / self.core.settings.preview_fps
            with self._lock:
                want = any(c not in self._no_frames for c in self._clients)
            if want:   # Vorschaubilder nur kodieren, wenn jemand sie haben will
                frames = {k: base64.b64encode(v).decode("ascii")
                          for k, v in self.core.engine.preview().items()}
                self.broadcast({"t": "frames", "d": frames}, frames=True)
                draft = self.core.engine.draft_preview()
                if draft is not None:
                    self.broadcast({"t": "dframes", "d": {k: base64.b64encode(v).decode("ascii")
                                                          for k, v in draft.items()}}, frames=True)
                layers = self.core.engine.draft_layers()
                if layers is not None:
                    self.broadcast({"t": "lframes", "d": [base64.b64encode(v).decode("ascii") for v in layers]},
                                   frames=True)
                info = self.core.engine.draft_info()
                if info is not None:   # Werte für Formel-Graph, Hüllkurven und Live-Punkte im Editor
                    self.broadcast({"t": "dinfo", "d": info}, frames=True)
            if self._clients:
                now = time.monotonic()
                if now - last_status >= self.STATUS_INTERVAL:
                    last_status = now
                    self.broadcast({"t": "live", "d": self.core.live()})
            time.sleep(period)


def create_app(core: Core) -> tuple[Flask, Hub]:
    app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 ** 3  # Set-Mitschnitte können groß sein
    app.secret_key = core.access.session_key
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_NAME="licht",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=60))
    sock = Sock(app)
    hub = Hub(core)
    app.config["UPDATER"] = Updater(log_dir=core.store.path / "logs")   # Tests ersetzen ihn
    access = core.access

    def authorized() -> bool:
        return access.allowed(request.remote_addr, session.get("pin"))

    @app.before_request
    def _guard():
        if request.path in ("/live", "/api/live", "/ws"):
            handy.note_remote(request.remote_addr)   # für „Handy verbinden“: welches Gerät war zuletzt da
        if authorized():
            return None
        path = request.path
        if path.startswith("/static/") or path in OPEN_PATHS:
            return None
        if path.startswith("/api/action/") and path.rsplit("/", 1)[-1] in LIVE_ACTIONS:
            return None
        if path == "/":
            return redirect("/live")
        if path == "/editor":
            return send_from_directory(STATIC, "pin.html")
        return jsonify(error="PIN nötig", pin=True), 401

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ConfigError("JSON-Objekt erwartet")
        return data

    @app.errorhandler(ConfigError)
    @app.errorhandler(ActionError)
    @app.errorhandler(AudioError)
    @app.errorhandler(exporter.ExportError)
    @app.errorhandler(party.PartyError)
    def _bad_request(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(NotFound)
    @app.errorhandler(NotInLibrary)
    def _not_found(e):
        return jsonify(error=str(e)), 404

    @app.get("/")
    def index():
        return redirect("/editor")

    @app.get("/editor")
    def editor():
        return send_from_directory(STATIC, "editor.html")

    @app.get("/live")
    def live_page():
        return send_from_directory(STATIC, "live.html")

    @app.get("/api/live/panel")
    def api_live_panel():
        return jsonify(core.live_panel())

    # ---------- PIN ----------

    @app.get("/api/pin")
    def api_pin_status():
        return jsonify(set=access.pin_set, ok=authorized(), local=request.remote_addr in LOCAL_ADDRS)

    @app.post("/api/pin/login")
    def api_pin_login():
        pin = str(body().get("pin", ""))
        if not access.check(pin):
            time.sleep(1.0)   # Durchprobieren bremsen
            return jsonify(error="PIN falsch"), 403
        session.permanent = True
        session["pin"] = access.token()
        return jsonify(ok=True)

    @app.post("/api/pin/logout")
    def api_pin_logout():
        session.pop("pin", None)
        return jsonify(ok=True)

    @app.put("/api/pin")
    def api_pin_set():
        try:
            access.set_pin(body().get("pin") or None)
        except PinError as e:
            raise ConfigError(str(e)) from e
        if access.pin_set:   # wer die PIN setzt, bleibt angemeldet
            session.permanent = True
            session["pin"] = access.token()
        return jsonify(set=access.pin_set)

    @app.get("/api/state")
    def api_state():
        return jsonify(core.state())

    # ---------- MIDI ----------

    @app.get("/api/midi")
    def api_midi():
        return jsonify(core.midi_info())

    @app.get("/api/midi/status")
    def api_midi_status():
        return jsonify(status=core.midi.status(), ports=core.midi.ports())

    @app.put("/api/midi")
    def api_midi_save():
        return jsonify(config=core.set_midi_config(body()))

    @app.post("/api/midi/connect")
    def api_midi_connect():
        b = body()
        core.update_settings({"midi": {"input": b.get("input") or None, "output": b.get("output") or None}})
        return jsonify(status=core.midi.status())

    @app.post("/api/midi/learn")
    def api_midi_learn():
        core.midi.learn(body().get("id"))
        return jsonify(status=core.midi.status())

    @app.post("/api/midi/send")
    def api_midi_send():
        try:
            core.midi.send_test(str(body().get("what", "")))
        except KeyError:
            raise ConfigError("Unbekanntes Signal") from None
        except RuntimeError as e:
            raise ConfigError(str(e)) from None
        return jsonify(ok=True)

    # ---------- Meldungen ----------

    def log_import(what: str, notes: list[str]) -> None:
        """Korrekturen beim Einlesen im Wortlaut festhalten: im Editor sind sie schnell wieder weg."""
        if notes:
            core.messages.add("warn", f"{what}: {len(notes)} Hinweis{'' if len(notes) == 1 else 'e'}", "Import", notes)

    @app.get("/api/messages")
    def api_messages():   # ?after=<Stand>: nur Neues seitdem
        return jsonify(core.messages.list(request.args.get("after", 0, type=int)))

    @app.delete("/api/messages")
    def api_messages_clear():
        core.messages.clear()
        return "", 204

    @app.post("/api/messages/report")
    def api_message_report():
        """Fehler, die Editor oder Live-Ansicht anzeigen. age: vor wie vielen Sekunden (ohne Verbindung gesammelt)."""
        b = body()
        source = str(b.get("source") or "Editor")
        if request.remote_addr not in LOCAL_ADDRS:
            source = f"{source[:50]} ({request.remote_addr})"
        age = b.get("age")
        core.messages.add(str(b.get("level")), b.get("text") or "", source, trace=str(b.get("trace") or ""),
                          age_s=float(age) if isinstance(age, (int, float)) else 0.0)
        return "", 204

    # ---------- Wunschliste ----------

    @app.get("/api/wishes")
    def api_wishes():
        return jsonify(items=core.wishes.list())

    @app.post("/api/wishes")
    def api_wish_add():
        try:
            return jsonify(items=core.wishes.add(body().get("text"), body().get("context", ""))), 201
        except ValueError as e:
            raise ConfigError(str(e)) from None

    @app.put("/api/wishes")
    def api_wishes_save():
        try:
            return jsonify(items=core.wishes.replace(body().get("items")))
        except ValueError as e:
            raise ConfigError(str(e)) from None

    @app.get("/api/version")
    def api_version():
        return jsonify({**app_version.info(), "address": handy.address(_real_port())})

    @app.get("/api/changelog")
    def api_changelog():
        return jsonify(entries=changelog.load())

    @app.get("/api/help")
    def api_help():   # ohne PIN, auch die Live-Ansicht hat Hilfe
        return jsonify(pages=hilfe.load())

    def _real_port() -> int:
        host_port = request.host.rsplit(":", 1)[-1] if ":" in request.host.split("]")[-1] else ""
        return int(host_port) if host_port.isdigit() else core.settings.web.port   # tatsächlicher Port, auch mit --port

    @app.get("/api/handy")
    def api_handy():   # Adresse für den QR-Code, zuletzt verbundene Geräte, auf Wunsch Firewall-Prüfung
        return jsonify(handy.status(_real_port(), request.args.get("firewall") == "1"))

    @app.post("/api/handy/firewall")
    def api_handy_firewall():   # Firewall reparieren: nur auf Knopfdruck, Windows fragt am Rechner nach Adminrechten
        b = body()
        for k in ("private", "public"):
            if not isinstance(b.get(k, False), bool):
                raise ConfigError(f"'{k}' muss true oder false sein")
        return jsonify(handy.repair(_real_port(), set_private=b.get("private", True), public=b.get("public", False)))

    @app.get("/api/live")
    def api_live():
        return jsonify(core.live())

    @app.post("/api/devices")
    def api_device_add():
        return jsonify(core.add_device(body()).model_dump(mode="json")), 201

    @app.put("/api/devices/<dev_id>")
    def api_device_update(dev_id: str):
        return jsonify(core.update_device(dev_id, body()).model_dump(mode="json"))

    @app.delete("/api/devices/<dev_id>")
    def api_device_delete(dev_id: str):
        core.delete_device(dev_id)
        return "", 204

    @app.put("/api/devices/<dev_id>/segments")
    def api_segments(dev_id: str):
        return jsonify(core.set_segments(dev_id, body().get("segments")))

    @app.get("/api/devices/<dev_id>/wled-segments")
    def api_wled_segments(dev_id: str):
        return jsonify(segments=core.wled_segments(dev_id))

    @app.get("/api/devices/<dev_id>/setup")
    def api_setup_plan(dev_id: str):
        return jsonify(core.setup_plan(dev_id))

    @app.post("/api/devices/<dev_id>/setup")
    def api_setup_apply(dev_id: str):
        b = body()
        keys = b.get("keys")
        if not isinstance(keys, list):
            raise ConfigError("'keys' muss eine Liste sein")
        reboot = b.get("reboot")
        if reboot is not None and not isinstance(reboot, bool):
            raise ConfigError("'reboot' muss true, false oder leer sein")
        return jsonify(core.setup_apply(dev_id, keys, reboot))

    @app.get("/api/devices/<dev_id>/wled")
    def api_wled_config(dev_id: str):
        return jsonify(core.wled_config(dev_id))

    @app.put("/api/devices/<dev_id>/wled")
    def api_wled_config_write(dev_id: str):
        b = body()
        reboot = b.get("reboot")
        if reboot is not None and not isinstance(reboot, bool):
            raise ConfigError("'reboot' muss true, false oder leer sein")
        if not isinstance(b.get("patch"), dict):
            raise ConfigError("'patch' muss ein Objekt sein")
        return jsonify(core.wled_config_write(dev_id, b["patch"], reboot))

    @app.get("/api/devices/<dev_id>/wled/backup")
    def api_wled_backup(dev_id: str):
        data = core.wled_backup(dev_id)
        resp = jsonify(data)
        name = f"wled-{data['device']}-{data['saved'][:10]}.json"
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        return resp

    @app.post("/api/devices/<dev_id>/wled/restore")
    def api_wled_restore(dev_id: str):
        b = body()
        return jsonify(core.wled_restore(dev_id, b.get("backup"), bool(b.get("reboot", True))))

    @app.post("/api/devices/<dev_id>/wled/copy")
    def api_wled_copy(dev_id: str):
        b = body()
        targets, parts = b.get("targets"), b.get("parts")
        if not (isinstance(targets, list) and all(isinstance(t, str) for t in targets) and targets):
            raise ConfigError("'targets' muss eine Liste von Geräten sein")
        if not (isinstance(parts, list) and all(isinstance(p, str) for p in parts) and parts):
            raise ConfigError("'parts' muss eine Liste sein")
        return jsonify(core.wled_copy(dev_id, targets, parts))

    @app.post("/api/devices/<dev_id>/reboot")
    def api_reboot(dev_id: str):
        core.reboot_device(dev_id)
        return jsonify(ok=True)

    @app.post("/api/latency")
    def api_latency():
        ids = body().get("devices")
        if ids is not None and not (isinstance(ids, list) and all(isinstance(i, str) for i in ids)):
            raise ConfigError("'devices' muss eine Liste von Geräte-IDs sein")
        return jsonify(core.measure_latency(ids))

    @app.post("/api/calibration")
    def api_calibrate():
        data = request.get_json(silent=True) or {}
        core.calibrate(str(data.get("color", "#ffffff")), float(data.get("brightness", 0.5)))
        return jsonify(ok=True)

    @app.delete("/api/calibration")
    def api_calibrate_stop():
        core.stop_calibration()
        return jsonify(ok=True)

    @app.post("/api/psus")
    def api_psu_add():
        return jsonify(core.add_psu(body()).model_dump(mode="json")), 201

    @app.put("/api/psus/<psu_id>")
    def api_psu_update(psu_id: str):
        return jsonify(core.update_psu(psu_id, body()).model_dump(mode="json"))

    @app.delete("/api/psus/<psu_id>")
    def api_psu_delete(psu_id: str):
        core.delete_psu(psu_id)
        return "", 204

    @app.put("/api/settings")
    def api_settings():
        return jsonify(core.update_settings(body()).model_dump(mode="json"))

    @app.post("/api/discover")
    def api_discover():
        data = request.get_json(silent=True) or {}
        return jsonify(core.discover(data.get("mode", "mdns"), data.get("cidr")))

    # ---------- Effekte ----------

    def effect_json(key: str, effect) -> dict:
        return {"id": key, "effect": effect.model_dump(mode="json")}

    @app.get("/api/effects")
    def api_effects():
        return jsonify(effects=core.effect_list(), errors=core.effects.errors,
                       folders=fx_folders.dump(core.effect_folders()))

    @app.get("/api/effect-folders")
    def api_effect_folders():
        return jsonify(fx_folders.dump(core.effect_folders()))

    @app.put("/api/effect-folders")
    def api_effect_folders_save():
        return jsonify(core.set_effect_folders(body()))

    @app.get("/api/effects/schema")
    def api_effect_schema():
        return jsonify(core.effect_schema())

    @app.get("/api/effects/<key>")
    def api_effect_get(key: str):
        return jsonify(effect_json(key, core.effects.get(key)))

    @app.post("/api/effects")
    def api_effect_create():
        b = body()
        key, effect = core.save_effect(b.get("effect"), folder=b.get("folder", False), after=b.get("after"))
        return jsonify(effect_json(key, effect)), 201

    @app.put("/api/effects/<key>")
    def api_effect_save(key: str):
        b = body()
        key, effect = core.save_effect(b.get("effect"), key, folder=b.get("folder", False))
        return jsonify({**effect_json(key, effect), "warnings": core.preset_conflicts(key)})

    @app.get("/api/effects/<key>/presets/<pid>")
    def api_preset_get(key: str, pid: str):
        return jsonify(core.get_preset(key, pid))

    @app.post("/api/effects/<key>/presets")
    def api_preset_create(key: str):
        return jsonify(core.save_preset(key, body())), 201

    @app.put("/api/effects/<key>/presets/<pid>")
    def api_preset_save(key: str, pid: str):
        return jsonify(core.save_preset(key, body(), pid))

    @app.delete("/api/effects/<key>/presets/<pid>")
    def api_preset_delete(key: str, pid: str):
        core.delete_preset(key, pid)
        return "", 204

    @app.delete("/api/effects/<key>")
    def api_effect_delete(key: str):
        core.delete_effect(key)
        return "", 204

    @app.get("/api/effects/<key>/export")
    def api_effect_export(key: str):
        """Ein Effekt mit seinen Presets als Datei, z. B. vom Handy aus herunterladen."""
        return Response(exporter.effect_json(core, key), mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{key}.json"'})

    @app.get("/api/effect-export")
    def api_effects_export():
        """Mehrere Effekte als ZIP: ?folder=<Ordner-ID> (sonst alle), ?ids=a,b,c (nur diese)."""
        raw = request.args.get("ids")
        ids = [x for x in raw.split(",") if x] if raw is not None else None
        name, data = exporter.effects_zip(core, request.args.get("folder") or None, ids)
        return Response(data, mimetype="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/party")
    def api_party():
        """„Für Party packen“: Datei für den Party-Player, dazu was drin ist und was nicht mitkam."""
        return jsonify(party.build(core))

    @app.post("/api/effects/import")
    def api_effect_import():
        effect, warnings = core.import_effect_text(str(body().get("text", "")))
        log_import(f"Effekt „{effect.name}“ eingelesen", warnings)
        return jsonify(effect=effect.model_dump(mode="json"), warnings=warnings)

    def upload_files() -> list[tuple[str, bytes]]:
        """Dateien für den Mehrfach-Import: als Formular (files) oder JSON {"files": [{"name", "text"}]}."""
        files = [(f.filename or "Datei", f.read()) for f in request.files.getlist("files")]
        data = request.get_json(silent=True)
        if not files and isinstance(data, dict) and isinstance(data.get("files"), list):
            files = [(str(x.get("name") or "Datei"), str(x.get("text") or "").encode())
                     for x in data["files"] if isinstance(x, dict)]
        if not files:
            raise ConfigError("Keine Dateien bekommen")
        return files

    @app.post("/api/import/check")
    def api_import_check():
        return jsonify(importer.check(core, upload_files()))

    @app.post("/api/import")
    def api_import():
        files = upload_files()
        raw = request.form.get("choices")
        data = request.get_json(silent=True)
        try:
            choices = json.loads(raw) if raw else (data.get("choices") if isinstance(data, dict) else None) or {}
        except json.JSONDecodeError:
            raise ConfigError("choices: kein gültiges JSON") from None
        if not isinstance(choices, dict):
            raise ConfigError("choices: Objekt erwartet")
        res = importer.apply(core, files, choices)
        for r in res["results"]:
            what = f"{r['kind_label']} „{r['name']}“" if r["kind"] and r["name"] else r["file"]
            if r["status"] == "failed":
                core.messages.add("error", f"{what} nicht importiert: {r['error']}", "Import", r["warnings"])
            elif r["status"] != "skipped":
                log_import(f"{what} importiert", r["warnings"])
        return jsonify(res)

    @app.post("/api/effects/prompt")
    def api_effect_prompt():
        data = body()
        return jsonify(text=core.effect_prompt(str(data.get("wish", "")), data.get("effect")))

    @app.post("/api/draft")
    def api_draft():
        data = body()
        if "inspect" in data:
            core.inspect_draft(data.get("inspect"))
        return jsonify(warnings=core.set_draft(data.get("target"), data.get("effect"), render=bool(data.get("render", True))))

    @app.post("/api/draft/inspect")
    def api_draft_inspect():
        core.inspect_draft(body().get("device"))
        return jsonify(ok=True)

    @app.post("/api/draft/test")
    def api_draft_test():
        core.preview_test(body())
        return jsonify(ok=True)

    @app.post("/api/live")
    def api_live_inline():
        data = body()
        effect = core.assign_inline(str(data.get("target", "*")), data.get("effect"))
        return jsonify(effect=effect.model_dump(mode="json"))

    # ---------- Playlists ----------

    @app.get("/api/playlists")
    def api_playlists():
        meta = {"genres": [{"id": g, "label": label, "structure": [{"kind": k, "bars": b} for k, b in s]}
                           for g, (label, s) in GENRES.items()],
                "segments": [{"id": k, "label": label, "section": sec} for k, (label, sec) in SEGMENT_KINDS.items()],
                "detection": DETECTION_LABELS, "kinds": KIND_LABELS, "origins": ORIGIN_LABELS}
        return jsonify(playlists=core.playlists.list(), errors=core.playlists.errors, playing=core.player.status(),
                       meta=meta)

    @app.post("/api/playlists")
    def api_playlist_create():
        key, pl = core.save_playlist(body().get("playlist"))
        return jsonify(id=key, playlist=pl.model_dump(mode="json")), 201

    @app.post("/api/playlists/prompt")
    def api_playlist_prompt():
        b = body()
        only = b.get("effects")
        if only is not None and (not isinstance(only, list) or not all(isinstance(x, str) for x in only)):
            raise ConfigError("effects: Liste von Effekt-IDs erwartet")
        return jsonify(text=core.playlist_prompt(str(b.get("wish", "")), only, str(b.get("song") or "")))

    @app.post("/api/playlists/import")
    def api_playlist_import():
        res = core.playlist_import(str(body().get("text", "")))
        log_import(f"Playlist „{res['playlist']['name']}“ eingelesen", res["warnings"])
        return jsonify(res)

    @app.post("/api/playlists/accept")
    def api_playlist_accept():
        key, effects = core.playlist_accept(body())
        return jsonify(id=key, effects=effects), 201

    @app.put("/api/playlists/<key>")
    def api_playlist_save(key: str):
        key, pl = core.save_playlist(body().get("playlist"), key)
        return jsonify(id=key, playlist=pl.model_dump(mode="json"))

    @app.delete("/api/playlists/<key>")
    def api_playlist_delete(key: str):
        core.delete_playlist(key)
        return "", 204

    # ---------- Raum ----------

    @app.post("/api/layout/<dev_id>")
    def api_layout(dev_id: str):
        return jsonify(core.preview_layout(dev_id, body()))

    @app.put("/api/groups")
    def api_groups():
        data = body()
        core.set_groups(data.get("groups"), data.get("renames"))
        return jsonify(groups=core.groups())

    @app.put("/api/geometry")
    def api_geometry():
        changes = body()
        if not all(isinstance(v, dict) for v in changes.values()):
            raise ConfigError("Erwartet {Geräte-ID: {Geometrie}}")
        core.update_geometries(changes)
        return jsonify(ok=True)

    # ---------- Audio ----------

    @app.get("/api/audio")
    def api_audio():
        return jsonify(core.audio.status())

    @app.get("/api/audio/devices")
    def api_audio_devices():
        return jsonify(core.audio.devices())

    @app.post("/api/audio/devices/refresh")
    def api_audio_devices_refresh():
        return jsonify(core.audio.refresh_devices())

    @app.post("/api/audio/asio")
    def api_audio_asio():
        enable = body().get("enable")
        if not isinstance(enable, bool):
            raise ConfigError("'enable' muss true oder false sein")
        return jsonify(core.set_asio(enable))

    @app.post("/api/audio/live")
    def api_audio_live():
        data = request.get_json(silent=True) or {}
        core.audio.start_live(data.get("device"))
        return jsonify(core.audio.status())

    @app.delete("/api/audio/source")
    def api_audio_stop():
        core.audio.stop_source()
        return jsonify(core.audio.status())

    @app.get("/api/audio/files")
    def api_audio_files():
        return jsonify(core.audio.list_files())

    @app.post("/api/audio/files")
    def api_audio_upload():
        f = request.files.get("file")
        if f is None or not f.filename:
            raise ConfigError("Keine Datei hochgeladen")
        return jsonify(name=core.audio.save_upload(f.filename, f)), 201

    @app.post("/api/audio/files/<path:name>/song")
    def api_audio_song(name: str):
        return jsonify(core.audio.song(name))

    @app.post("/api/audio/files/<path:name>/calibrate")
    def api_audio_calibrate(name: str):
        b = body()
        values = b.get("values") if isinstance(b.get("values"), dict) else None
        return jsonify(core.audio.calibrate(name, str(b.get("punch") or "normal"), values))

    @app.post("/api/audio/files/<path:name>/calibrate/prompt")
    def api_audio_calibrate_prompt(name: str):
        b = body()
        return jsonify(text=core.audio.calibrate_prompt(name, str(b.get("punch") or "normal"), str(b.get("wish") or "")[:500]))

    @app.post("/api/audio/files/<path:name>/calibrate/answer")
    def api_audio_calibrate_answer(name: str):
        b = body()
        return jsonify(core.audio.calibrate_answer(name, str(b.get("text") or "")[:20000], str(b.get("punch") or "normal")))

    @app.get("/api/audio/files/<path:name>/zip")
    def api_audio_zip(name: str):
        data = core.audio.diagnose_zip(name)
        return Response(data, mimetype="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{Path(name).stem}.zip"'})

    @app.delete("/api/audio/files/<path:name>")
    def api_audio_delete(name: str):
        core.audio.delete_file(name)
        return "", 204

    @app.get("/api/audio/band-usage")
    def api_band_usage():
        return jsonify(core.band_usage())

    # ---------- Band-Profile ----------

    @app.get("/api/audio/profiles")
    def api_band_profiles():
        return jsonify(items=core.band_profiles.list())

    @app.post("/api/audio/profiles")
    def api_band_profile_save():
        try:
            pid = core.band_profiles.save_current(body().get("name"), body().get("description"), core.settings.audio)
        except ValueError as e:
            raise ConfigError(str(e)) from None
        return jsonify(id=pid, items=core.band_profiles.list()), 201

    @app.post("/api/audio/profiles/import")
    def api_band_profile_import():
        data = request.get_json(silent=True)
        if isinstance(data, dict) and isinstance(data.get("text"), str):
            data = data["text"]
        try:
            pid, notes = core.band_profiles.import_data(data, core.settings.audio)
        except ValueError as e:
            raise ConfigError(str(e)) from None
        log_import("Band-Profil importiert", notes)
        return jsonify(id=pid, notes=notes, items=core.band_profiles.list()), 201

    @app.post("/api/audio/profiles/<path:pid>/apply")
    def api_band_profile_apply(pid: str):
        return jsonify(core.apply_band_profile(pid).model_dump(mode="json"))

    @app.get("/api/audio/profiles/<path:pid>")
    def api_band_profile_get(pid: str):
        try:
            return jsonify(core.band_profiles.export(pid))
        except KeyError:
            raise NotFound(f"Band-Profil {pid} gibt es nicht") from None

    @app.delete("/api/audio/profiles/<path:pid>")
    def api_band_profile_delete(pid: str):
        try:
            core.band_profiles.delete(pid)
        except KeyError:
            raise NotFound(f"Band-Profil {pid} gibt es nicht") from None
        except ValueError as e:
            raise ConfigError(str(e)) from None
        return "", 204

    @app.post("/api/audio/open")
    def api_audio_open():
        return jsonify(core.audio.open_file(str(body().get("name", ""))))

    @app.get("/api/audio/timeline")
    def api_audio_timeline():
        tl = core.audio.timeline()
        return jsonify(timeline=tl, analysis=core.audio.status()["analysis"])

    @app.post("/api/quit")
    def api_quit():
        """Knopf „Programm beenden“ im Editor: Daten sichern, Autostart-Wächter anhalten, beenden."""
        stop = app.config.get("SHUTDOWN")
        if stop is None:
            return jsonify(error="Beenden ist hier nicht verfügbar"), 503
        result = core.sync_data()
        # Läuft das Programm per Autostart, startet der Wächter es sonst gleich wieder
        stop_flag = core.store.path / "logs" / "STOP"
        try:
            stop_flag.parent.mkdir(parents=True, exist_ok=True)
            stop_flag.touch()
        except OSError:
            pass
        threading.Timer(0.5, stop).start()   # erst antworten, dann beenden
        return jsonify(result)

    @app.post("/api/restart")
    def api_restart():
        """Knopf „Neu starten“ im Editor: Daten committen (Hochladen erst beim nächsten Beenden, das ginge
        sonst ins Netz und dauert), beenden und frisch starten. Wer neu startet, steht in cmd_serve:
        Autostart bzw. start-windows.bat, sonst startet sich das Programm selbst wieder."""
        stop = app.config.get("SHUTDOWN")
        if stop is None:
            return jsonify(error="Neustart ist hier nicht verfügbar"), 503
        app.config["RESTART"] = True
        core.push_on_exit = False
        try:   # liegt eine Stopp-Datei, würde der Autostart-Wächter aufhören statt neu zu starten
            (core.store.path / "logs" / "STOP").unlink(missing_ok=True)
        except OSError:
            pass
        threading.Timer(0.3, stop).start()   # erst antworten, dann beenden
        return jsonify(ok=True, started=app_version.STARTED)

    @app.get("/api/update")
    def api_update_check():
        """Gibt es auf GitHub einen neueren Stand? ?force=1 fragt sofort, sonst höchstens alle 10 Minuten.
        prepared: wie weit „Update laden“ ist."""
        upd = app.config["UPDATER"]
        return jsonify({**upd.check(force=request.args.get("force") == "1"), "prepared": upd.prepared()})

    @app.get("/api/update/stand")
    def api_update_state():
        """Nur wie weit „Update laden“ ist, ohne GitHub zu fragen. Nach dem Neustart: hat das Update geklappt?"""
        return jsonify(app.config["UPDATER"].prepared())

    @app.post("/api/update/laden")
    def api_update_prepare():
        """Knopf „Update laden“: neuen Stand und Pakete im Hintergrund holen, das Licht läuft weiter."""
        try:
            return jsonify(app.config["UPDATER"].prepare())
        except (RuntimeError, OSError) as e:
            raise ConfigError(f"Update ließ sich nicht laden: {e}") from None

    @app.post("/api/update/neustart")
    def api_update_restart():
        """Knopf „Jetzt neu starten“ nach „Update laden“: Update-Skript starten (Linux/macOS: für nach dem Beenden
        vormerken), dann selbst beenden. Das Skript setzt den geholten Stand ein und startet wieder."""
        stop = app.config.get("SHUTDOWN")
        if stop is None:
            return jsonify(error="Neustart ist hier nicht verfügbar"), 503
        upd = app.config["UPDATER"]
        port = int(app.config.get("PORT") or core.settings.web.port)
        try:
            res = upd.restart(port)
        except (RuntimeError, OSError) as e:
            raise ConfigError(f"Neustart ließ sich nicht starten: {e}") from None
        # Wie beim Update-Skript: nur committen, hochgeladen wird beim nächsten normalen Beenden.
        # Die Stopp-Datei hält den Autostart-Wächter an, neu starten soll erst das Skript mit dem neuen Stand.
        core.push_on_exit = False
        stop_flag = core.store.path / "logs" / "STOP"
        try:
            stop_flag.parent.mkdir(parents=True, exist_ok=True)
            stop_flag.touch()
        except OSError:
            pass
        threading.Timer(0.3, stop).start()   # erst antworten, dann beenden
        return jsonify(ok=True, port=port, started=app_version.STARTED, **res)

    @app.post("/api/update")
    def api_update_start():
        """Knopf „Jetzt aktualisieren“: update-windows.bat in eigenem Fenster starten.

        Das Skript sichert die Daten, beendet dieses Programm, holt den neuen Stand und startet
        wieder so, wie es vorher lief (Autostart oder Fenster)."""
        upd = app.config["UPDATER"]
        port = int(app.config.get("PORT") or core.settings.web.port)
        try:
            upd.start(port)
        except (RuntimeError, OSError) as e:
            raise ConfigError(f"Update ließ sich nicht starten: {e}") from None
        return jsonify(ok=True, port=port)

    @app.post("/api/shutdown")
    def api_shutdown():
        # Nur vom eigenen Rechner aus (für "service uninstall"), nie aus dem Netz
        if request.remote_addr not in ("127.0.0.1", "::1"):
            return jsonify(error="Nur lokal erlaubt"), 403
        stop = app.config.get("SHUTDOWN")
        if stop is None:
            return jsonify(error="Nicht verfügbar"), 503
        # Update-Skript und „service uninstall“: nur committen, nicht hochladen. Das Skript holt gleich
        # danach den neuen Stand, hochgeladen wird beim nächsten normalen Beenden.
        core.push_on_exit = False
        stop()
        return jsonify(ok=True)

    @app.get("/api/actions")
    def api_actions():
        return jsonify(core.actions.catalog())

    @app.post("/api/action/<name>")
    def api_action(name: str):  # ohne PIN nur Live-Aktionen, das prüft _guard
        data = request.get_json(silent=True) or {}
        core.actions.run(name, data)
        return jsonify(ok=True)

    @sock.route("/ws")
    def ws_route(ws):
        full = authorized()   # ohne PIN nur Live-Aktionen
        hub.add(ws)
        try:
            while True:
                raw = ws.receive()
                if raw is None:
                    break
                try:
                    msg = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if msg.get("t") == "hello":
                    hub.want_frames(ws, bool(msg.get("frames", True)))
                elif msg.get("t") == "action":
                    reply: dict[str, Any] = {"t": "result", "id": msg.get("id"), "ok": True}
                    name = str(msg.get("name"))
                    if not full and name not in LIVE_ACTIONS:
                        hub.send(ws, {**reply, "ok": False, "error": "PIN nötig"})
                        continue
                    try:
                        core.actions.run(name, msg.get("params") or {})
                    except (ActionError, KeyError, ConfigError, AudioError) as e:
                        reply.update(ok=False, error=str(e))
                    hub.send(ws, reply)
        finally:
            hub.remove(ws)

    return app, hub
