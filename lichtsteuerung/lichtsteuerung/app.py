"""Web-Backend: REST-API, WebSocket und Auslieferung der Oberfläche."""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, redirect, request, send_from_directory
from flask_sock import Sock

from .actions import ActionError
from .audio.engine import AudioError
from .core import ConfigError, Core, NotFound
from .effects.library import EffectNotFound

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"


class Hub:
    """Verbundene Browser: Vorschau-Bilder und Status per WebSocket verteilen."""

    STATUS_INTERVAL = 0.25

    def __init__(self, core: Core):
        self.core = core
        self._clients: dict[Any, threading.Lock] = {}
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

    def broadcast(self, msg: dict[str, Any]) -> None:
        with self._lock:
            clients = list(self._clients)
        for ws in clients:
            self.send(ws, msg)

    def _on_change(self, what: str) -> None:
        if what in ("config", "effects"):
            self.broadcast({"t": what})

    def _run(self) -> None:
        last_status = 0.0
        while not self._stop.is_set():
            period = 1.0 / self.core.settings.preview_fps
            if self._clients:
                frames = {k: base64.b64encode(v).decode("ascii")
                          for k, v in self.core.engine.preview().items()}
                self.broadcast({"t": "frames", "d": frames})
                draft = self.core.engine.draft_preview()
                if draft is not None:
                    self.broadcast({"t": "dframes", "d": {k: base64.b64encode(v).decode("ascii")
                                                          for k, v in draft.items()}})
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
    sock = Sock(app)
    hub = Hub(core)

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ConfigError("JSON-Objekt erwartet")
        return data

    @app.errorhandler(ConfigError)
    @app.errorhandler(ActionError)
    @app.errorhandler(AudioError)
    def _bad_request(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(NotFound)
    @app.errorhandler(EffectNotFound)
    def _not_found(e):
        return jsonify(error=str(e)), 404

    @app.get("/")
    def index():
        return redirect("/editor")

    @app.get("/editor")
    def editor():
        return send_from_directory(STATIC, "editor.html")

    @app.get("/api/state")
    def api_state():
        return jsonify(core.state())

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
        return jsonify(effects=core.effects.list(), errors=core.effects.errors)

    @app.get("/api/effects/schema")
    def api_effect_schema():
        return jsonify(core.effect_schema())

    @app.get("/api/effects/<key>")
    def api_effect_get(key: str):
        return jsonify(effect_json(key, core.effects.get(key)))

    @app.post("/api/effects")
    def api_effect_create():
        key, effect = core.save_effect(body().get("effect"))
        return jsonify(effect_json(key, effect)), 201

    @app.put("/api/effects/<key>")
    def api_effect_save(key: str):
        key, effect = core.save_effect(body().get("effect"), key)
        return jsonify(effect_json(key, effect))

    @app.delete("/api/effects/<key>")
    def api_effect_delete(key: str):
        core.delete_effect(key)
        return "", 204

    @app.post("/api/effects/import")
    def api_effect_import():
        effect, warnings = core.import_effect_text(str(body().get("text", "")))
        return jsonify(effect=effect.model_dump(mode="json"), warnings=warnings)

    @app.post("/api/effects/prompt")
    def api_effect_prompt():
        data = body()
        return jsonify(text=core.effect_prompt(str(data.get("wish", "")), data.get("effect")))

    @app.post("/api/draft")
    def api_draft():
        data = body()
        return jsonify(warnings=core.set_draft(data.get("target"), data.get("effect")))

    @app.post("/api/live")
    def api_live_inline():
        data = body()
        effect = core.assign_inline(str(data.get("target", "*")), data.get("effect"))
        return jsonify(effect=effect.model_dump(mode="json"))

    # ---------- Raum ----------

    @app.post("/api/layout/<dev_id>")
    def api_layout(dev_id: str):
        return jsonify(core.preview_layout(dev_id, body()))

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

    @app.delete("/api/audio/files/<path:name>")
    def api_audio_delete(name: str):
        core.audio.delete_file(name)
        return "", 204

    @app.post("/api/audio/open")
    def api_audio_open():
        return jsonify(core.audio.open_file(str(body().get("name", ""))))

    @app.get("/api/audio/timeline")
    def api_audio_timeline():
        tl = core.audio.timeline()
        return jsonify(timeline=tl, analysis=core.audio.status()["analysis"])

    @app.get("/api/actions")
    def api_actions():
        return jsonify(core.actions.catalog())

    @app.post("/api/action/<name>")
    def api_action(name: str):
        data = request.get_json(silent=True) or {}
        core.actions.run(name, data)
        return jsonify(ok=True)

    @sock.route("/ws")
    def ws_route(ws):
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
                if msg.get("t") == "action":
                    reply: dict[str, Any] = {"t": "result", "id": msg.get("id"), "ok": True}
                    try:
                        core.actions.run(str(msg.get("name")), msg.get("params") or {})
                    except (ActionError, KeyError) as e:
                        reply.update(ok=False, error=str(e))
                    hub.send(ws, reply)
        finally:
            hub.remove(ws)

    return app, hub
