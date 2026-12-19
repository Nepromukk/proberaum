"""Gemeinsamer Kern: hält Konfiguration, Render-Schleife, Überwachung und Aktionen zusammen.

Browser (und später MIDI) sprechen nur mit dem Kern. Der Kern prüft, speichert
(mit Git-Commit) und reicht Änderungen an die Render-Schleife weiter.
"""

from __future__ import annotations

import copy
import logging
import threading
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from . import discovery, geometry, netcheck, segments, wled, wled_config, wled_setup
from .access import Access
from .actions import ActionError, ActionRegistry
from .audio.engine import AudioEngine, AudioError
from .datastore import DataStore
from .effects import formula
from .effects import docs as effect_docs
from .effects import folders as fx_folders
from .effects.library import EffectLibrary, EffectNotFound, faders_used
from .effects.model import MOD_SOURCE_LABELS, Effect, compact
from .timing import to_seconds
from .effects.presets import Preset, PresetError, PresetNotFound, PresetStore
from .effects.presets import apply as apply_preset
from .effects.presets import diff as preset_diff
from .effects.prompt import build_prompt
from .effects.validate import EffectError, extract_json, validate_effect
from .engine import Engine
from .models import (ROLE_SOURCES, Device, Geometry, Psu, Settings, check_segments, device_color_gain, device_limit_a,
                     device_max_brightness)
from . import midi as midi_mod
from .wishes import Wishes
from .playlists import GENRES, Playlist, PlaylistLibrary, PlaylistPlayer
from .playlists import parse as parse_playlist
from . import playlist_prompt
from .bandprofiles import BandProfiles, merged as merge_band_profile
from .monitor import DeviceMonitor
from .naming import parse_with_settings
from .scenes import Scene, SceneEntry, SceneLibrary

log = logging.getLogger(__name__)

STOP_FADE_S = 1.0   # „Alles stoppen“: kurz ausblenden statt hart schwarz
ROOM_FADE_S = 2.0   # Raumlicht an und aus: weich überblenden


def _level(value: Any) -> float:
    """Intensität aus der Anschlagstärke (0..1); kaputte Werte zählen als voll."""
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return 1.0


def _scaled(effect: Effect, level: float) -> Effect:
    """Effekt mit gedämpfter Gesamthelligkeit (leicht angeschlagenes Pad). Voll = unverändert."""
    if level >= 1.0:
        return effect
    return effect.model_copy(update={"brightness": round(effect.brightness * level, 4)})

class ConfigError(Exception):
    """Ungültige Eingabe. Die Meldung ist für Menschen gedacht."""


class NotFound(KeyError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "nicht gefunden"


DEFAULT_ASSIGNMENTS = {"*": {"effect": "glut"}}


def _validation_message(e: ValidationError) -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err["loc"])
        msg = err["msg"].removeprefix("Value error, ")   # Text aus eigenen Prüfungen ohne pydantic-Vorsatz
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


class Core:
    def __init__(self, data_dir: Path, use_git: bool = True):
        self.store = DataStore(data_dir, use_git=use_git)
        self._synced_at = -1   # Daten beim Beenden schon gesichert?
        self.push_on_exit = True
        self.access = Access(self.store.path)
        self.settings: Settings = self.store.load_settings()
        # Montierte Geräte an ihre Fläche setzen, falls Raummaße von Hand geändert wurden
        self.devices: list[Device] = [geometry.place(d, self.settings) for d in self.store.load_devices()]
        self.psus: list[Psu] = self.store.load_psus()
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str], None]] = []

        self.effects = EffectLibrary(self.store)
        self.presets = PresetStore(self.store)
        self.scenes = SceneLibrary(self.store)
        self.playlists = PlaylistLibrary(self.store)
        self.monitor = DeviceMonitor(self.settings.status_interval_s)
        self.monitor.set_devices(segments.controllers(self.devices))
        runtime = self.store.load_runtime()
        self.active_scene: str | None = runtime.get("scene")
        self.calibration: dict[str, Any] | None = None   # Farbabgleich läuft: Testfarbe + gesicherte Zuweisungen
        self.scene_modified: bool = bool(runtime.get("scene_modified", False))
        self.audio = AudioEngine(self.settings.audio, self.store.path / "recordings")
        self.engine = Engine(self.settings, self.devices, self.psus, resolve=self.monitor.addr,
                             runtime=runtime, assignments=self._restore_assignments(runtime),
                             context=self._frame_context)
        self.engine.set_event_clock(self.audio.next_event_in)
        self.audio.wake = self.engine.wake
        self.actions = ActionRegistry()
        self._register_actions()
        self.actions.on_run(self._after_action)
        self._last_levels: dict[str, float] = {}
        self.midi = midi_mod.Midi(self.store, self.actions.run, self._midi_state, self._midi_tempo,
                                  levels_fn=self._midi_levels)
        self.wishes = Wishes(self.store)
        self.band_profiles = BandProfiles(self.store)
        # Was über der Szene liegt (Effekt-Pads und Effekte aus der Live-Ansicht), damit Beenden zurückholt, was darunter lief:
        # Pad-Platz (int) bzw. "fx:<Effekt>:<Preset>" → {"spec": Spec, "prev": {Ziel: Spec|None}}
        self._pads: dict[int | str, dict[str, Any]] = {}
        self._pad_lock = threading.RLock()
        self._room: dict[str, Any] | None = None   # Raumlicht an: Stand davor, den das Ausschalten zurückholt

        self._runtime_dirty = threading.Event()
        self._stop = threading.Event()
        self._saver = threading.Thread(target=self._save_runtime_loop, name="runtime-saver", daemon=True)

        self.player = PlaylistPlayer(self._playlist_apply, self.effect_variant, lambda: self.audio.tracker.bpm,
                                     label=self._effect_label)
        self._player_wake = threading.Event()
        self._player_thread = threading.Thread(target=self._playlist_loop, name="playlist", daemon=True)

    # ---------- Lebenszyklus ----------

    def start(self) -> None:
        self.monitor.start()
        self.engine.start()
        self._saver.start()
        self._player_thread.start()
        self.midi.ensure_scene_notes([s["id"] for s in self.scenes.list()])
        self.midi.start()
        self.midi.connect(self.settings.midi.input, self.settings.midi.output)
        if self.settings.audio.source == "live":
            try:
                self.audio.start_live(retry=True)   # Soundkarte noch nicht eingesteckt: verbindet, sobald sie da ist
            except AudioError as e:
                log.warning("Live-Eingang nicht gestartet: %s", e)

    def stop(self) -> None:
        self._stop.set()
        self._runtime_dirty.set()
        self._player_wake.set()
        self._saver.join(timeout=3)
        self.midi.stop()
        self.audio.shutdown()
        self.engine.stop()
        self.monitor.stop()
        self.store.save_runtime(self.runtime_data())

    # ---------- MIDI ----------

    def _frame_context(self, dt: float):
        """Kontext fürs Bild aus der Audio-Engine, Beat/Takt/Drop gehen nebenbei an den MIDI-Ausgang."""
        ctx = self.audio.context(dt)
        self._last_levels = {**ctx.levels, "buildup": ctx.buildup}   # dasselbe, was das Licht sieht (inkl. Vorlauf)
        m = getattr(self, "midi", None)
        if m is not None and ctx.triggers:
            m.triggers(ctx.triggers)
        return ctx

    def _midi_state(self) -> dict[str, Any]:
        snap = self.engine.snapshot()
        live, rt = snap.get("live") or {}, snap.get("runtime") or {}
        a = self.audio.analyzer
        return {"scene": self.active_scene, "pads": self.active_pads(), "room": self.room_on(),
                "blackout": bool(rt.get("blackout")), "flash": bool(live.get("flash")),
                "strobe": bool(live.get("strobe")), "frozen": bool(live.get("frozen")),
                "groups_off": list(rt.get("groups_off") or []),
                "section": a.snapshot().section if a is not None else "silence"}

    def _midi_levels(self) -> dict[str, float]:
        return self._last_levels

    def _midi_cc_sources(self) -> list[dict[str, str]]:
        """Pegel, die als Regler (CC) rausgehen können: Bänder, Gesamtpegel, Rollen, Build-up."""
        a = self.settings.audio
        out = [{"key": b.id, "label": b.name} for b in a.bands]
        out.append({"key": "volume", "label": "Gesamtpegel"})
        labels = {"synth": "Synth", "vocal": "Vocal", "hihat": "Hi-Hats"}
        out += [{"key": r, "label": labels.get(r, r)} for r in ROLE_SOURCES]
        out.append({"key": "buildup", "label": "Build-up-Spannung"})
        return out

    def _midi_tempo(self) -> tuple[float, float]:
        au = self.audio
        return au.tracker.bpm, au.tracker.position(au.audio_now() + au.lookahead)

    def midi_info(self) -> dict[str, Any]:
        scenes = self.scenes.list()
        return {"config": self.midi.config_dict(), "status": self.midi.status(), "ports": self.midi.ports(),
                "functions": midi_mod.functions(scenes, self.groups(), self.playlists.list()),
                "events": [{"key": k, "label": lbl, "held": held} for k, (lbl, _, held) in midi_mod.OUT_EVENTS.items()],
                "conditions": midi_mod.SECTION_CONDITIONS,
                "rates": [{"value": v, "label": lbl} for v, lbl in midi_mod.RATES.items()],
                "rate_events": list(midi_mod.RATE_EVENTS),
                "cc_sources": self._midi_cc_sources(), "velocity_actions": list(midi_mod.VELOCITY_ACTIONS),
                "feedback_actions": list(midi_mod.FEEDBACK_ACTIONS), "cc_start": midi_mod.CC_START,
                "scenes": [{"id": s["id"], "name": s["name"]} for s in scenes],
                "settings": self.settings.midi.model_dump(mode="json")}

    def set_midi_config(self, data: Any) -> dict[str, Any]:
        try:
            cfg = self.midi.set_config(data)
        except ValidationError as e:
            raise ConfigError(f"MIDI: {_validation_message(e)}") from e
        except ValueError as e:
            raise ConfigError(str(e)) from e
        self.midi.ensure_scene_notes([s["id"] for s in self.scenes.list()])
        return cfg

    def sync_data(self) -> dict[str, Any]:
        """Beim Beenden: Daten committen und (falls eingestellt) zu GitHub hochladen.

        Zweiter Aufruf ohne neue Änderungen (z. B. erst per Knopf, dann beim Herunterfahren) macht nichts.
        """
        if not self.store.git_enabled or not self.settings.git.auto_commit:
            return {"committed": False, "pushed": None, "error": None, "push_error": None, "skipped": True}
        last = self.store.last_sync
        if self._synced_at == self.store.changes and last is not None:
            return last   # seit dem letzten Versuch nichts gespeichert (auch nach einem Fehler nicht nochmal probieren)
        res = self.store.sync(push=self.settings.git.push and self.push_on_exit)
        self._synced_at = self.store.changes
        if res["error"]:
            log.warning("Daten nicht gesichert: %s", res["error"])
        elif res["push_error"]:
            log.warning("Daten gesichert, aber nicht hochgeladen: %s", res["push_error"])
        else:
            log.info("Daten gesichert%s", ", hochgeladen" if res["pushed"] else "")
        return res

    def on_change(self, fn: Callable[[str], None]) -> None:
        """fn(was) wird aufgerufen bei 'config' oder 'runtime'."""
        self._listeners.append(fn)

    def _notify(self, what: str) -> None:
        for fn in self._listeners:
            try:
                fn(what)
            except Exception:
                log.exception("Listener-Fehler")

    def _runtime_changed(self) -> None:
        self._runtime_dirty.set()
        self._notify("runtime")

    def _after_action(self, name: str, params: dict[str, Any]) -> None:
        if name.startswith("live."):   # Flash, Strobo, Freeze: nur für den Moment, nichts zu speichern
            return
        if name in ("effect.assign", "effect.unassign") and self.active_scene:
            self.scene_modified = True
        self._runtime_changed()

    def runtime_data(self) -> dict[str, Any]:
        return {**self.engine.runtime_state(), "scene": self.active_scene, "scene_modified": self.scene_modified}

    def _save_runtime_loop(self) -> None:
        # Fader-Bewegungen erzeugen viele Änderungen: höchstens alle 2 s speichern
        while not self._stop.is_set():
            self._runtime_dirty.wait()
            if self._stop.is_set():
                return
            self._stop.wait(2.0)
            self._runtime_dirty.clear()
            try:
                self.store.save_runtime(self.runtime_data())
            except OSError as e:
                log.warning("runtime.json nicht gespeichert: %s", e)

    def _apply(self, message: str, what: str) -> None:
        """Nach jeder Konfigurationsänderung: speichern, weiterreichen, melden."""
        if what == "devices":
            self.store.save_devices(self.devices, message)
            self.monitor.set_devices(segments.controllers(self.devices))
        elif what == "psus":
            self.store.save_psus(self.psus, message)
        elif what == "settings":
            self.store.save_settings(self.settings, message)
            self.monitor.interval_s = self.settings.status_interval_s
            self.audio.update_settings(self.settings.audio)
        self.engine.set_config(self.settings, self.devices, self.psus)
        self._notify("config")

    # ---------- Geräte ----------

    def get_device(self, dev_id: str) -> Device:
        for d in self.devices:
            if d.id == dev_id:
                return d
        raise NotFound(f"Gerät '{dev_id}' gibt es nicht")

    def _controller(self, dev_id: str) -> Device:
        """Das WLED-Gerät hinter einer ID: bei Segmenten der Controller."""
        dev = self.get_device(dev_id)
        return self.get_device(dev.controller) if dev.controller else dev

    @staticmethod
    def _check_segments(devices: list[Device]) -> None:
        try:
            check_segments(devices)
        except ValueError as e:
            raise ConfigError(str(e)) from e

    def _validate_device(self, data: dict[str, Any], replacing: str | None = None) -> Device:
        try:
            dev = Device.model_validate(data)
        except ValidationError as e:
            raise ConfigError(_validation_message(e)) from e
        if dev.controller is not None:   # Netzwerk, Netzteil und Stromgrenze hat der Controller
            dev = dev.model_copy(update={"host": "", "mac": None, "psu": None, "current_limit_a": None})
        if dev.id != replacing and any(d.id == dev.id for d in self.devices):
            raise ConfigError(f"Gerät '{dev.id}' gibt es schon")
        if dev.psu is not None and not any(p.id == dev.psu for p in self.psus):
            raise ConfigError(f"Netzteil '{dev.psu}' gibt es nicht")
        if dev.type is not None and dev.type not in self.settings.device_types:
            raise ConfigError(f"Gerätetyp '{dev.type}' gibt es nicht")
        return dev

    def add_device(self, data: dict[str, Any]) -> Device:
        with self._lock:
            # Typ fehlt, ID passt zum (optionalen) Namensschema → Typ und Standards daraus
            if data.get("type") is None and isinstance(data.get("id"), str):
                parsed = parse_with_settings(data["id"], self.settings)
                type_key = self.settings.type_for_digit(parsed.digit) if parsed else None
                if type_key:
                    dtype = self.settings.device_types[type_key]
                    data = {**data, "type": type_key}
                    if "geometry" not in data:
                        data["geometry"] = {"shape": dtype.shape, "length_m": dtype.length_m}
            dev = geometry.place(self._validate_device(data), self.settings)
            self._check_segments([*self.devices, dev])
            self.devices = [*self.devices, dev]
            self._apply(f"Gerät {dev.id} hinzugefügt", "devices")
            return dev

    def update_device(self, dev_id: str, changes: dict[str, Any]) -> Device:
        with self._lock:
            old = self.get_device(dev_id)
            dev = self._validate_device({**old.model_dump(mode="json"), **changes}, replacing=dev_id)
            dev = geometry.place(dev, self.settings)   # Länge/Pixel geändert → Lage an der Fläche neu
            new = [dev if d.id == dev_id else d for d in self.devices]
            if dev.id != dev_id:   # umbenannt: Segmente hängen weiter dran
                new = [d.model_copy(update={"controller": dev.id}) if d.controller == dev_id else d for d in new]
            self._check_segments(new)
            self.devices = new
            msg = f"Gerät {dev_id} geändert" if dev.id == dev_id else f"Gerät {dev_id} → {dev.id}"
            self._apply(msg, "devices")
            return dev

    def delete_device(self, dev_id: str) -> None:
        """Gerät entfernen, ein Controller samt seinen Segmenten."""
        with self._lock:
            self.get_device(dev_id)
            segs = [d.id for d in self.devices if d.controller == dev_id]
            self.devices = [d for d in self.devices if d.id != dev_id and d.controller != dev_id]
            self._apply(f"Gerät {dev_id} entfernt" + (f" (mit {len(segs)} Segmenten)" if segs else ""), "devices")

    # ---------- Segmente ----------

    def set_segments(self, ctrl_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        """Alle Segmente eines Geräts auf einmal setzen: [{id?, name, start, count}], start ab 0.
        Bekannte IDs behalten Lage, Gruppen usw., fehlende werden gelöscht. Leere Liste = nicht mehr aufgeteilt."""
        if not isinstance(items, list) or len(items) > 64:
            raise ConfigError("segments: Liste erwartet (höchstens 64 Segmente)")
        with self._lock:
            ctrl = self.get_device(ctrl_id)
            if ctrl.controller is not None:
                raise ConfigError(f"{ctrl_id} ist selbst ein Segment")
            old = {d.id: d for d in self.devices if d.controller == ctrl_id}
            taken = {d.id for d in self.devices}
            segs: list[Device] = []
            for i, it in enumerate(items, 1):
                if not isinstance(it, dict):
                    raise ConfigError(f"Segment {i}: Objekt erwartet")
                try:
                    start, count = int(it.get("start")), int(it.get("count"))
                except (TypeError, ValueError):
                    raise ConfigError(f"Segment {i}: Start und Anzahl als Zahl angeben") from None
                if count < 1 or start < 0:
                    raise ConfigError(f"Segment {i}: mindestens eine LED, Start ab LED 1")
                name = str(it.get("name") or "").strip()[:60]
                prev = old.get(it.get("id"))
                if prev is not None:
                    seg = prev.model_copy(update={"name": name, "start": start, "pixel_count": count})
                    if (start, count) != (prev.start, prev.pixel_count) and self._default_place(ctrl, prev) == prev.geometry:
                        # noch nicht verschoben: Lage folgt dem neuen Bereich
                        seg = seg.model_copy(update={"geometry": segments.default_geometry(ctrl, start, count, self.settings)})
                else:
                    sid = segments.next_id(ctrl_id, taken)
                    taken.add(sid)
                    try:
                        seg = Device(id=sid, name=name, controller=ctrl_id, start=start, pixel_count=count,
                                     geometry=segments.default_geometry(ctrl, start, count, self.settings))
                    except ValidationError as e:
                        raise ConfigError(f"Segment {i}: {_validation_message(e)}") from e
                segs.append(geometry.place(seg, self.settings))
            new: list[Device] = []
            for d in self.devices:
                if d.controller == ctrl_id:
                    continue
                new.append(d)
                if d.id == ctrl_id:
                    new.extend(segs)
            self._check_segments(new)
            self.devices = new
            gone = sorted(set(old) - {s.id for s in segs})
            msg = (f"{ctrl_id} nicht mehr aufgeteilt" if not segs
                   else f"{ctrl_id} in {len(segs)} Segmente aufgeteilt" if not old else f"Segmente von {ctrl_id} geändert")
            self._apply(msg, "devices")
        warnings = []
        for s in self.scenes.list():
            used = sorted({e["target"] for e in s["entries"]} & set(gone))
            if used:
                warnings.append(f"Szene „{s['name']}“ nutzt noch {', '.join(used)}")
        return {"segments": [s.id for s in segs], "warnings": warnings}

    def _default_place(self, ctrl: Device, seg: Device) -> Geometry:
        g = segments.default_geometry(ctrl, seg.start, seg.pixel_count, self.settings)
        return geometry.place(seg.model_copy(update={"geometry": g}), self.settings).geometry

    def wled_segments(self, dev_id: str) -> list[dict[str, Any]]:
        """Segmente, wie sie in WLED eingestellt sind (zum Übernehmen): [{name, start, count}]."""
        ctrl = self._controller(dev_id)
        try:
            state = wled.get_json(ctrl.host, "/json/state", ctrl.http_port, timeout=3.0)
        except wled.WledError as e:
            raise ConfigError(f"{ctrl.id} nicht erreichbar: {e}") from e
        return segments.from_wled(state if isinstance(state, dict) else {})

    # ---------- Gruppen ----------

    def groups(self) -> list[str]:
        return sorted({g for d in self.devices for g in d.groups}, key=str.lower)

    def set_groups(self, groups: dict[str, list[str]], renames: dict[str, str] | None = None) -> list[str]:
        """Alle Gruppen auf einmal setzen: {Name: [Geräte-IDs]}. Fehlende Gruppen werden gelöscht.
        renames {alt: neu} zieht Szenen und laufende Zuweisungen mit. Liefert Hinweise."""
        if not isinstance(groups, dict):
            raise ConfigError("groups: Objekt {Name: [Geräte]} erwartet")
        renames = renames or {}
        clean: dict[str, set[str]] = {}
        ids = {d.id for d in self.devices}
        for raw, members in groups.items():
            name = str(raw).strip()
            if not name or len(name) > 40 or "," in name or ":" in name:
                raise ConfigError(f"Gruppenname '{raw}': 1–40 Zeichen, ohne Komma und Doppelpunkt")
            if name.lower() in {n.lower() for n in clean}:
                raise ConfigError(f"Gruppe '{name}' doppelt")
            if not isinstance(members, list):
                raise ConfigError(f"Gruppe '{name}': Liste von Geräten erwartet")
            unknown = [m for m in members if m not in ids]
            if unknown:
                raise NotFound(f"Gerät {', '.join(map(str, unknown))} gibt es nicht")
            clean[name] = set(members)
        with self._lock:
            before = set(self.groups())
            self.devices = [d.model_copy(update={"groups": sorted((g for g, m in clean.items() if d.id in m),
                                                                  key=str.lower)})
                            for d in self.devices]
            self._apply("Gruppen geändert", "devices")
        renamed = {o: n for o, n in renames.items() if o in before and n in clean and o != n}
        for old, new in renamed.items():
            self.engine.rename_group(old, new)
        for old in before - set(clean) - set(renamed):
            self.engine.rename_group(old, None)
        # Szenen mitziehen (umbenannt) bzw. warnen (gelöscht)
        warnings = []
        for s in self.scenes.list():
            targets = [e["target"] for e in s["entries"]]
            if any(t[6:] in renamed for t in targets if t.startswith("group:")):
                scene = self.scenes.get(s["id"])
                entries = [e.model_copy(update={"target": f"group:{renamed[e.target[6:]]}"})
                           if e.target.startswith("group:") and e.target[6:] in renamed else e for e in scene.entries]
                self.save_scene(scene.model_copy(update={"entries": entries}).model_dump(mode="json"), s["id"])
            gone = sorted({t[6:] for t in targets if t.startswith("group:")} - set(clean) - set(renamed))
            for g in gone:
                warnings.append(f"Gruppe „{g}“ gibt es nicht mehr, Szene „{s['name']}“ nutzt sie noch")
        return warnings

    # ---------- Einrichtung (nur auf Knopfdruck) ----------

    def setup_plan(self, dev_id: str) -> dict[str, Any]:
        dev = self._controller(dev_id)
        try:
            return wled_setup.plan(dev, self.settings)
        except wled.WledError as e:
            raise ConfigError(f"{dev_id} nicht erreichbar: {e}") from e

    def setup_apply(self, dev_id: str, keys: list[str], reboot: bool | None = None) -> dict[str, Any]:
        dev = self._controller(dev_id)
        try:
            return wled_setup.apply(dev, self.settings, list(keys), reboot)
        except wled.WledError as e:
            raise ConfigError(f"{dev_id} nicht erreichbar: {e}") from e

    # ---------- WLED-Konfiguration (volle Konfig, nur auf Knopfdruck) ----------

    def _wled_call(self, dev_id: str, fn, *args):
        dev = self._controller(dev_id)
        try:
            return fn(dev, *args)
        except wled.WledError as e:
            raise ConfigError(f"{dev_id} nicht erreichbar: {e}") from e
        except ValueError as e:
            raise ConfigError(str(e)) from e

    def wled_config(self, dev_id: str) -> dict[str, Any]:
        return self._wled_call(dev_id, wled_config.read)

    def wled_config_write(self, dev_id: str, patch: Any, reboot: bool | None) -> dict[str, Any]:
        return self._wled_call(dev_id, wled_config.write, patch, reboot)

    def wled_backup(self, dev_id: str) -> dict[str, Any]:
        return self._wled_call(dev_id, wled_config.backup)

    def wled_restore(self, dev_id: str, data: Any, reboot: bool) -> dict[str, Any]:
        return self._wled_call(dev_id, wled_config.restore, data, reboot)

    def wled_copy(self, src_id: str, targets: list[str], parts: list[str]) -> dict[str, Any]:
        """Ausgewählte Teile der Konfiguration von einem Gerät auf andere übertragen."""
        src = self.wled_config(src_id)
        try:
            patch = wled_config.copy_patch(src["cfg"], parts)
        except ValueError as e:
            raise ConfigError(str(e)) from e
        done, errors = [], []
        for t in targets:
            if self._controller(t).id == self._controller(src_id).id:
                continue
            try:
                self.wled_config_write(t, patch, None)
                done.append(t)
            except ConfigError as e:
                errors.append(str(e))
        return {"done": done, "errors": errors}

    def reboot_device(self, dev_id: str) -> None:
        dev = self._controller(dev_id)
        try:
            wled.post_json(dev.host, "/json/state", {"rb": True}, dev.http_port, timeout=2.0)
        except wled.WledError as e:
            raise ConfigError(f"{dev_id}: Neustart fehlgeschlagen: {e}") from e

    def measure_latency(self, ids: list[str] | None = None) -> dict[str, Any]:
        """Funkstrecke zu den Geräten messen und einen Startwert für den Licht-Vorlauf vorschlagen."""
        devs = (list({c.id: c for c in (self._controller(i) for i in ids)}.values()) if ids
                else [d for d in segments.controllers(self.devices) if d.enabled])
        targets = {}
        for d in devs:
            a = self.monitor.addr(d)
            targets[d.id] = (a[0] if a else d.host, d.http_port)
        results = netcheck.measure_many(targets)
        status = self.monitor.status()
        for k, r in results.items():
            r["wifi_signal"] = (status.get(k) or {}).get("wifi_signal")
        return {"devices": results,
                "suggest_ms": netcheck.suggest_lookahead_ms(results, {d.id: d.pixel_count for d in devs}),
                "current_ms": self.settings.audio.latency_comp_ms}

    # ---------- Netzteile ----------

    def get_psu(self, psu_id: str) -> Psu:
        for p in self.psus:
            if p.id == psu_id:
                return p
        raise NotFound(f"Netzteil '{psu_id}' gibt es nicht")

    def _validate_psu(self, data: dict[str, Any], replacing: str | None = None) -> Psu:
        try:
            psu = Psu.model_validate(data)
        except ValidationError as e:
            raise ConfigError(_validation_message(e)) from e
        if psu.id != replacing and any(p.id == psu.id for p in self.psus):
            raise ConfigError(f"Netzteil '{psu.id}' gibt es schon")
        return psu

    def add_psu(self, data: dict[str, Any]) -> Psu:
        with self._lock:
            data = {"budget_factor": self.settings.power.psu_budget_factor, **data}
            psu = self._validate_psu(data)
            self.psus = [*self.psus, psu]
            self._apply(f"Netzteil {psu.id} hinzugefügt", "psus")
            return psu

    def update_psu(self, psu_id: str, changes: dict[str, Any]) -> Psu:
        with self._lock:
            old = self.get_psu(psu_id)
            psu = self._validate_psu({**old.model_dump(mode="json"), **changes}, replacing=psu_id)
            self.psus = [psu if p.id == psu_id else p for p in self.psus]
            if psu.id != psu_id:  # Umbenennung an den Geräten nachziehen
                self.devices = [d.model_copy(update={"psu": psu.id}) if d.psu == psu_id else d
                                for d in self.devices]
                self.store.save_devices(self.devices, f"Netzteil {psu_id} → {psu.id}")
            self._apply(f"Netzteil {psu_id} geändert", "psus")
            return psu

    def delete_psu(self, psu_id: str) -> None:
        with self._lock:
            self.get_psu(psu_id)
            self.psus = [p for p in self.psus if p.id != psu_id]
            if any(d.psu == psu_id for d in self.devices):
                self.devices = [d.model_copy(update={"psu": None}) if d.psu == psu_id else d
                                for d in self.devices]
                self.store.save_devices(self.devices, f"Netzteil {psu_id} von Geräten gelöst")
                self.monitor.set_devices(segments.controllers(self.devices))
            self._apply(f"Netzteil {psu_id} entfernt", "psus")

    # ---------- Einstellungen ----------

    def update_settings(self, changes: dict[str, Any]) -> Settings:
        with self._lock:
            merged = self.settings.model_dump(mode="json")
            for key, value in changes.items():
                # Unterobjekte (power, git, web) zusammenführen statt ersetzen
                if isinstance(value, dict) and isinstance(merged.get(key), dict) and key != "device_types":
                    merged[key] = {**merged[key], **value}
                else:
                    merged[key] = value
            try:
                new = Settings.model_validate(merged)
            except ValidationError as e:
                raise ConfigError(_validation_message(e)) from e
            in_use = sorted({d.type for d in self.devices if d.type and d.type not in new.device_types})
            if in_use:
                raise ConfigError(f"Gerätetyp {', '.join(in_use)} wird noch von Geräten verwendet")
            self.settings = new
            placed = self._placed(self.devices)
            if placed != self.devices:   # Raummaße/Typlängen geändert: montierte Geräte wandern mit
                self.devices = placed
                self.store.save_devices(self.devices, "Positionen an neue Raummaße angepasst")
                self.monitor.set_devices(segments.controllers(self.devices))
            self._apply("Einstellungen geändert", "settings")
        self.midi.connect(self.settings.midi.input, self.settings.midi.output)
        return self.settings

    def apply_band_profile(self, pid: str) -> Settings:
        """Band-Profil laden: seine Werte in die Audio-Einstellungen übernehmen."""
        try:
            prof = self.band_profiles.get(pid)
        except KeyError:
            raise NotFound(f"Band-Profil {pid} gibt es nicht") from None
        try:
            audio = merge_band_profile(self.settings.audio, prof["audio"])
        except ValueError as e:
            raise ConfigError(str(e)) from None
        return self.update_settings({"audio": audio.model_dump(mode="json")})

    def set_asio(self, enable: bool) -> dict[str, Any]:
        st = self.audio.check_asio(enable)   # wirft bei Problemen, dann bleibt die Einstellung unverändert
        self.update_settings({"audio": {"asio": enable}})
        return st

    # ---------- Suche ----------

    def discover(self, mode: str = "mdns", cidr: str | None = None, timeout: float = 3.0) -> list[dict]:
        if mode == "scan":
            if not cidr:
                raise ConfigError("Für den Scan ein Netz angeben, z. B. 192.168.50.0/24")
            try:
                found = discovery.scan_subnet(cidr, settings=self.settings)
            except ValueError as e:
                raise ConfigError(str(e)) from e
        elif mode == "mdns":
            found = discovery.discover_mdns(timeout, settings=self.settings)
        else:
            raise ConfigError(f"Unbekannte Suchart: {mode}")

        known_hosts = {(d.host, d.http_port): d.id for d in self.devices}
        known_ids = {d.id for d in self.devices}
        known_macs = {d.mac: d.id for d in self.devices if d.mac}
        out = []
        for f in found:
            dev = f.to_device(self.settings)
            existing = (known_hosts.get((f.host, f.http_port))
                        or (dev.id if dev.id in known_ids else None)
                        or known_macs.get(dev.mac or ""))
            out.append({
                "device": dev.model_dump(mode="json"),
                "names": f.names,
                "wled_version": (f.info or {}).get("ver"),
                "known_as": existing,
            })
        return out

    # ---------- Effekte ----------

    def resolve_spec(self, spec: dict[str, Any]) -> Effect:
        """{"effect": id, "preset"?: id} oder {"inline": {...}} → Effekt."""
        if isinstance(spec.get("effect"), str):
            return self.effect_variant(spec["effect"], spec.get("preset"))
        if isinstance(spec.get("inline"), dict):
            return validate_effect(spec["inline"])[0]
        raise ConfigError("Zuweisung braucht 'effect' (ID) oder 'inline' (Effekt)")

    def _restore_assignments(self, runtime: dict[str, Any]) -> dict[str, tuple[dict, Effect]]:
        out: dict[str, tuple[dict, Effect]] = {}
        specs = runtime.get("assignments") or DEFAULT_ASSIGNMENTS
        for target, spec in specs.items():
            try:
                out[target] = (spec, self.resolve_spec(spec))
            except (ConfigError, EffectError, EffectNotFound, NotFound, TypeError, AttributeError) as e:
                log.warning("Gespeicherte Zuweisung für %s ignoriert: %s", target, e)
        if not out and "*" not in specs:
            try:
                out["*"] = (DEFAULT_ASSIGNMENTS["*"], self.resolve_spec(DEFAULT_ASSIGNMENTS["*"]))
            except EffectNotFound:
                pass
        return out

    def _check_target(self, target: str) -> None:
        if target == "*" or target.startswith("group:"):
            return
        self.get_device(target)

    def assign_effect(self, target: str, effect_id: str, preset: str | None = None) -> None:
        self._check_target(target)
        spec = {"effect": effect_id, **({"preset": preset} if preset else {})}
        self.engine.assign(target, spec, self.effect_variant(effect_id, preset))

    # ---------- Presets ----------

    def effect_variant(self, effect_id: str, preset_id: str | None) -> Effect:
        """Effekt aus der Bibliothek, mit Preset angewendet. ConfigError, wenn das Preset nicht passt."""
        base = self.effects.get(effect_id)
        if not preset_id:
            return base
        try:
            p = self.presets.get(effect_id, preset_id)
        except PresetNotFound as e:
            raise NotFound(str(e)) from None
        try:
            return apply_preset(base, p.changes, p.name)
        except PresetError as e:
            raise ConfigError(f"Preset „{p.name}“ von {base.name} passt nicht mehr: {e}") from e

    def _variants(self, effect_id: str) -> dict[str | None, Effect]:
        base = self.effects.get(effect_id)
        out: dict[str | None, Effect] = {None: base}
        for pid, p in self.presets.of(effect_id).items():
            try:
                out[pid] = apply_preset(base, p.changes, p.name)
            except PresetError:
                pass   # passt nicht mehr: läuft wie der Effekt, Hinweis in der Liste
        return out

    def preset_list(self, effect_id: str) -> list[dict[str, Any]]:
        base = self.effects.get(effect_id) if self.effects.exists(effect_id) else None
        out = []
        for pid, p in sorted(self.presets.of(effect_id).items(), key=lambda kv: kv[1].name.lower()):
            error = None
            if base is not None:
                try:
                    apply_preset(base, p.changes)
                except PresetError as e:
                    error = str(e)
            out.append({"id": pid, "name": p.name, "error": error})
        return out

    def effect_folders(self) -> fx_folders.Layout:
        """Ordner und eigene Reihenfolge der Bibliothek, bereinigt (fehlende Effekte hinten dran)."""
        names = {k: e.name for k, e in self.effects.items().items()}
        try:
            raw = self.store.read_json(fx_folders.FILE)
        except FileNotFoundError:
            raw = {}
        except Exception as e:   # kaputte Datei: Bibliothek trotzdem zeigen, flach
            log.warning("%s: %s", fx_folders.FILE, e)
            raw = {}
        try:
            layout = fx_folders.Layout.model_validate(raw)
        except ValidationError as e:
            log.warning("%s ungültig, Ordner werden ignoriert: %s", fx_folders.FILE, _validation_message(e))
            layout = fx_folders.Layout()
        return fx_folders.normalize(layout, names)

    def set_effect_folders(self, data: Any, message: str = "Effekt-Ordner geändert") -> dict[str, Any]:
        try:
            layout = fx_folders.Layout.model_validate(data)
        except ValidationError as e:
            raise ConfigError(f"Ordner: {_validation_message(e)}") from e
        layout = fx_folders.normalize(layout, {k: e.name for k, e in self.effects.items().items()})
        with self._lock:
            self.store.write_json(fx_folders.FILE, fx_folders.dump(layout), message)
        self._notify("effects")
        return fx_folders.dump(layout)

    def _place_effect(self, key: str, folder: str | None, after: str | None) -> None:
        """Effekt in einen Ordner legen. folder None/"" = oberste Ebene."""
        layout = self.effect_folders()
        if folder and folder not in fx_folders.folder_paths(layout):
            raise ConfigError("Diesen Ordner gibt es nicht mehr")
        moved = fx_folders.place(layout, key, folder or None, after)
        if moved != layout:
            with self._lock:
                self.store.write_json(fx_folders.FILE, fx_folders.dump(moved), f"Effekt {key} einsortiert")

    def effect_list(self) -> list[dict[str, Any]]:
        """Bibliothek für die Oberfläche, mit Presets je Effekt."""
        return [{**e, "presets": self.preset_list(e["id"])} for e in self.effects.list()]

    def preset_conflicts(self, effect_id: str) -> list[str]:
        return [f"Preset „{p['name']}“ passt nicht mehr: {p['error']}" for p in self.preset_list(effect_id) if p["error"]]

    def get_preset(self, effect_id: str, preset_id: str) -> dict[str, Any]:
        p = self.presets.get(effect_id, preset_id) if self.presets.exists(effect_id, preset_id) else None
        if p is None:
            raise NotFound(f"Preset '{preset_id}' für Effekt '{effect_id}' gibt es nicht")
        effect = self.effect_variant(effect_id, preset_id)
        return {"id": preset_id, "name": p.name, "changes": p.changes, "effect": effect.model_dump(mode="json")}

    def save_preset(self, effect_id: str, data: dict[str, Any], preset_id: str | None = None) -> dict[str, Any]:
        """Preset aus einem bearbeiteten Effekt: gespeichert werden nur die Abweichungen vom Effekt.
        Ohne preset_id neu (Name nötig), sonst überschreiben (Name optional)."""
        base = self.effects.get(effect_id)
        old = None
        if preset_id is not None:
            if not self.presets.exists(effect_id, preset_id):
                raise NotFound(f"Preset '{preset_id}' für Effekt '{effect_id}' gibt es nicht")
            old = self.presets.get(effect_id, preset_id)
        name = str(data.get("name") or (old.name if old else "")).strip()
        if not name or len(name) > 40:
            raise ConfigError("Name des Presets: 1–40 Zeichen")
        if preset_id is None and any(p.name.lower() == name.lower() for p in self.presets.of(effect_id).values()):
            raise ConfigError(f"Preset „{name}“ gibt es schon")
        variant, _ = self.parse_effect(data.get("effect"), lenient=False)
        try:
            changes = preset_diff(base, variant)
        except PresetError as e:
            raise ConfigError(str(e)) from e
        if not changes:
            raise ConfigError("Das Preset ist genau wie der Effekt. Erst etwas ändern, dann speichern")
        with self._lock:
            pid = self.presets.save(effect_id, Preset(name=name, changes=changes), preset_id)
        self.engine.update_effect(effect_id, self._variants(effect_id))
        self._notify("effects")
        return self.get_preset(effect_id, pid)

    def import_presets(self, effect_id: str, presets: dict[str, Preset]) -> None:
        """Presets aus einer Effekt-Datei übernehmen. Gibt es den Namen schon, wird das vorhandene ersetzt."""
        by_name = {p.name.lower(): pid for pid, p in self.presets.of(effect_id).items()}
        incoming = {by_name.get(p.name.lower(), pid): p for pid, p in presets.items()}
        with self._lock:
            self.presets.put_many(effect_id, incoming, f"Presets für {effect_id} importiert")
        self.engine.update_effect(effect_id, self._variants(effect_id))
        self._notify("effects")

    def delete_preset(self, effect_id: str, preset_id: str) -> list[str]:
        if not self.presets.exists(effect_id, preset_id):
            raise NotFound(f"Preset '{preset_id}' für Effekt '{effect_id}' gibt es nicht")
        name = self.presets.get(effect_id, preset_id).name
        with self._lock:
            self.presets.delete(effect_id, preset_id)
        self.engine.update_effect(effect_id, self._variants(effect_id))
        self._notify("effects")
        return [f"Szene „{s['name']}“ nutzt das Preset „{name}“ noch, sie zeigt dort jetzt den Effekt ohne Preset"
                for s in self.scenes.list()
                if any(e["effect"] == effect_id and e.get("preset") == preset_id for e in s["entries"])]

    def assign_inline(self, target: str, data: dict[str, Any]) -> Effect:
        self._check_target(target)
        effect, _ = self.parse_effect(data, lenient=False)
        self.engine.assign(target, {"inline": compact(effect)}, effect)
        if self.active_scene:
            self.scene_modified = True
        self._runtime_changed()
        return effect

    @staticmethod
    def parse_effect(data: Any, lenient: bool) -> tuple[Effect, list[str]]:
        try:
            return validate_effect(data, lenient=lenient)
        except EffectError as e:
            raise ConfigError("; ".join(e.errors)) from e

    def import_effect_text(self, text: str) -> tuple[Effect, list[str]]:
        """KI-Antwort (Text mit JSON) tolerant einlesen."""
        try:
            data = extract_json(text)
        except EffectError as e:
            raise ConfigError("; ".join(e.errors)) from e
        effect, warnings = self.parse_effect(data, lenient=True)
        return effect, warnings + self.unknown_sources(effect)

    @staticmethod
    def _sources(effect: Effect) -> set[str]:
        return {m.source for holder in (effect, *effect.layers) for m in holder.mods}

    def unknown_sources(self, effect: Effect) -> list[str]:
        """Hinweise auf Quellen, die weder ein Band noch eine feste Quelle sind (liefern 0)."""
        known = {b.id for b in self.settings.audio.bands} | set(MOD_SOURCE_LABELS)
        out = [f"Quelle „{x}“ gibt es nicht (kein Frequenzband in den Audio-Einstellungen), sie liefert 0"
               for x in sorted(self._sources(effect) - known)]
        # Formeln: unbekannte Namen gelten als Band-ID, fehlt das Band, sind sie 0 (z. B. Tippfehler)
        names: set[str] = set()
        for layer in effect.layers:
            if layer.generator == "formula":
                names |= formula.band_names(layer.color) | formula.band_names(layer.bright)
        out += [f"Formel: „{x}“ kennt das Programm nicht (kein Frequenzband, keine Variable), es ist immer 0"
                for x in sorted(names - known)]
        return out

    def band_usage(self) -> dict[str, list[str]]:
        """Welche Effekte (samt Presets) welches Band als Quelle nutzen, für die Warnung beim Löschen."""
        out: dict[str, list[str]] = {}
        fixed = set(MOD_SOURCE_LABELS)
        for e in self.effects.list():
            for pid, eff in self._variants(e["id"]).items():
                name = eff.name   # Preset-Varianten heißen „Effekt – Preset“
                for src in sorted(self._sources(eff) - fixed):
                    out.setdefault(src, []).append(name)
        return out

    def save_effect(self, data: dict[str, Any], effect_id: str | None = None,
                    folder: str | None | bool = False, after: str | None = None) -> tuple[str, Effect]:
        """folder=False: Ordner nicht anfassen; None/"" = oberste Ebene, sonst Ordner-ID."""
        effect, _ = self.parse_effect(data, lenient=False)
        if effect_id is not None:
            self.effects.get(effect_id)  # muss existieren
        if folder not in (False, None, "") and folder not in fx_folders.folder_paths(self.effect_folders()):
            raise ConfigError("Diesen Ordner gibt es nicht mehr")
        with self._lock:
            key = self.effects.save(effect, effect_id)
        if folder is not False:
            self._place_effect(key, folder or None, after)
        self.engine.update_effect(key, self._variants(key))
        self._notify("effects")
        return key, effect

    def delete_effect(self, effect_id: str) -> None:
        with self._lock:
            self.effects.delete(effect_id)
            self.presets.delete_effect(effect_id)
        self._notify("effects")

    def set_draft(self, target: str | None, data: dict[str, Any] | None, render: bool = True) -> list[str]:
        """Entwurf aus dem Effekt-Editor für die Vorschau. render=False: nur prüfen (3D-Vorschau aus)."""
        if data is None:
            self.engine.set_draft(None, None)
            return []
        if target:
            self._check_target(target)
        effect, warnings = self.parse_effect(data, lenient=True)
        self.engine.set_draft(target or "*", effect if render else None)
        return warnings + self.unknown_sources(effect)

    def inspect_draft(self, device: Any) -> None:
        """Gerät, dessen Ebenen der Editor einzeln bekommt (Ebenen-Streifen, Pixel-Lupe). None = erstes im Ziel."""
        if device is not None and not isinstance(device, str):
            raise ConfigError("Gerät muss eine ID sein")
        self.engine.set_inspect(device[:128] if device else None)

    def preview_test(self, data: dict[str, Any]) -> None:
        """Test-Auslöser der Effekt-Vorschau: Impuls und/oder festgehaltener Abschnitt, nur für den Entwurf."""
        from .effects.modulation import SECTION_SOURCES, TRIGGER_SOURCES
        pulse = data.get("pulse")
        if pulse is not None and pulse not in TRIGGER_SOURCES:
            raise ConfigError(f"Unbekannter Impuls „{pulse}“")
        set_section = "section" in data
        section = data.get("section")
        if section is not None and f"sec_{section}" not in SECTION_SOURCES:
            raise ConfigError(f"Unbekannter Abschnitt „{section}“")
        self.engine.test_signal(pulse, section, set_section)

    def preview_scene(self, data: dict[str, Any] | None) -> list[str]:
        """Entwurf einer Szene im Raum zeigen (Szenen-Editor), ohne sie zu speichern oder live zu schalten."""
        if data is None:
            self.engine.set_draft_map(None)
            return []
        entries = data.get("entries") if isinstance(data, dict) else None
        if not isinstance(entries, list):
            raise ConfigError("Szene ohne Zuweisungen")
        effects: dict[str, Effect] = {}
        warnings: list[str] = []
        for e in entries[:64]:
            if not isinstance(e, dict) or not isinstance(e.get("effect"), str):
                continue
            target = str(e.get("target") or "*")
            try:
                effects[target] = self.effect_variant(e["effect"], e.get("preset") or None)
            except EffectNotFound:
                warnings.append(f"Effekt '{e['effect']}' für {target} fehlt")
            except (ConfigError, NotFound) as err:
                warnings.append(f"{target}: {err}")
        self.engine.set_draft_map(effects)
        return warnings

    def effect_prompt(self, wish: str, current: dict[str, Any] | None) -> str:
        cur = self.parse_effect(current, lenient=True)[0] if current else None
        examples = [self.effects.get(k) for k in ("glut-drop-blitz", "kristallfunkeln", "beat-lauflicht")
                    if self.effects.exists(k)]
        if not examples:
            examples = [e for e in (self.effects.get(x["id"]) for x in self.effects.list()[:2])]
        return build_prompt(wish, cur, examples, segments.build(self.devices, self.settings).units, self.settings)

    def effect_schema(self) -> dict[str, Any]:
        return {"json_schema": Effect.model_json_schema(), "catalog": effect_docs.catalog()}

    # ---------- Farbabgleich ----------

    def calibrate(self, color: str = "#ffffff", brightness: float = 0.5) -> None:
        """Alle Geräte zeigen dieselbe Testfarbe. Die bisherigen Zuweisungen werden gesichert."""
        effect, _ = self.parse_effect({"name": "Farbabgleich", "brightness": brightness,
                                       "layers": [{"generator": "gradient", "colors": [color]}]}, lenient=False)
        if self.calibration is None:
            self.engine.sync()
            self.calibration = {"backup": dict(self.engine.runtime_state().get("assignments") or {})}
        self.calibration.update(color=color, brightness=brightness)
        self.engine.set_assignments({"*": ({"inline": compact(effect)}, effect)}, 0.0)

    def stop_calibration(self) -> None:
        if self.calibration is None:
            return
        backup = self.calibration["backup"]
        self.calibration = None
        restored: dict[str, tuple[dict, Effect]] = {}
        for target, spec in backup.items():
            try:
                restored[target] = (spec, self.resolve_spec(spec))
            except (ConfigError, EffectError, EffectNotFound, NotFound):
                pass
        self.engine.set_assignments(restored, 0.5)

    # ---------- Szenen ----------

    def activate_scene(self, scene_id: str, fade_s: float | None = None) -> list[str]:
        """Szene aktivieren, mit Überblendung. Liefert Hinweise (z. B. fehlende Effekte)."""
        scene = self.scenes.get(scene_id)
        self.player.stop()   # Szene von Hand: die Playlist würde sie sonst gleich wieder überschreiben
        assignments: dict[str, tuple[dict, Effect]] = {}
        warnings: list[str] = []
        for e in scene.entries:
            try:
                base = self.effects.get(e.effect)
            except EffectNotFound:
                warnings.append(f"Effekt '{e.effect}' für {e.target} fehlt")
                continue
            try:
                spec = {"effect": e.effect, **({"preset": e.preset} if e.preset else {})}
                assignments[e.target] = (spec, self.effect_variant(e.effect, e.preset))
            except (ConfigError, NotFound) as err:
                warnings.append(f"{e.target}: {err}, läuft ohne Preset")
                assignments[e.target] = ({"effect": e.effect}, base)
        fade = to_seconds(scene.fade_s, scene.fade_unit, self.audio.tracker.bpm) if fade_s is None else max(0.0, float(fade_s))
        self.engine.set_assignments(assignments, fade)
        self.engine.set_freeze(False)   # sonst bliebe die neue Szene unsichtbar
        with self._pad_lock:
            self._pads.clear()          # Pads gehören zur alten Szene, ihre Zuweisungen ersetzt die neue
        self.active_scene, self.scene_modified = scene_id, False
        self._runtime_changed()
        return warnings

    # ---------- Playlists ----------

    def _effect_label(self, effect_id: str) -> str:
        try:
            return self.effects.get(effect_id).name
        except EffectNotFound:
            return effect_id

    def _music_position(self) -> tuple[float, str, dict[str, float]]:
        """Position in Takten, Abschnitt und Pegel der Analyse (ohne Audio: normal, alles 0)."""
        au = self.audio
        bar = au.tracker.bar_position(au.audio_now())
        a = au.analyzer
        if a is None:
            return bar, "normal", {}
        snap = a.snapshot()
        return bar, snap.section, dict(snap.levels)

    def _playlist_apply(self, assignments: dict[str, tuple[dict, Effect]], fade_s: float, drive: str | None = None) -> None:
        self.engine.set_assignments(assignments, fade_s, drive)
        self.engine.set_freeze(False)
        with self._pad_lock:
            self._pads.clear()
        self.active_scene, self.scene_modified = None, False
        self._runtime_changed()

    def _playlist_loop(self) -> None:
        """Abschnitte und Takte verfolgen, solange eine Playlist läuft (25-mal pro Sekunde)."""
        while not self._stop.is_set():
            if not self.player.active:
                self._player_wake.wait(1.0)
                self._player_wake.clear()
                continue
            try:
                bar, section, levels = self._music_position()
                if self.player.tick(bar, section, levels):
                    self._notify("runtime")
            except Exception:
                log.exception("Playlist: Fehler beim Weiterschalten")
            self._stop.wait(0.04)

    def _check_playlist(self, pl: Playlist) -> None:
        refs = pl.effect_refs()
        missing = sorted({e for e, _ in refs if not self.effects.exists(e)})
        if missing:
            raise ConfigError(f"Effekt {', '.join(missing)} gibt es nicht")
        bad = sorted({f"{p} ({e})" for e, p in refs if p and not self.presets.exists(e, p)})
        if bad:
            raise ConfigError(f"Preset {', '.join(bad)} gibt es nicht")
        known = {b.id for b in self.settings.audio.bands} | {"volume", *ROLE_SOURCES}
        unknown = sorted(pl.sources() - known)
        if unknown:
            raise ConfigError(f"Band {', '.join(unknown)} gibt es nicht (Tab Audio → Bänder)")

    def save_playlist(self, data: Any, playlist_id: str | None = None) -> tuple[str, Playlist]:
        try:
            pl = parse_playlist(data)
        except ValueError as e:
            raise ConfigError(str(e)) from None
        self._check_playlist(pl)
        if playlist_id is not None:
            self.playlists.get(playlist_id)
        with self._lock:
            key = self.playlists.save(pl, playlist_id)
        if self.player.playlist_id == key:
            self.player.replace(pl)
        self._notify("playlists")
        return key, pl

    def delete_playlist(self, playlist_id: str) -> None:
        with self._lock:
            self.playlists.delete(playlist_id)
        if self.player.playlist_id == playlist_id:
            self.player.stop()
        self._notify("playlists")

    def start_playlist(self, playlist_id: str, index: int = 0) -> None:
        pl = self.playlists.get(playlist_id)
        self._check_playlist(pl)
        bar, section, _ = self._music_position()
        self.player.start(playlist_id, pl, int(index), bar, section)
        self._player_wake.set()
        self._notify("runtime")

    # ---------- KI-Playlist-Generator ----------

    def _sources_known(self) -> set[str]:
        return {b.id for b in self.settings.audio.bands} | {"volume", *ROLE_SOURCES}

    def playlist_prompt(self, wish: str, only: list[str] | None = None, song: str = "") -> str:
        """only: IDs der Effekte, die mitgehen sollen (None = alle). Unbekannte IDs fallen weg."""
        examples = [self.effects.get(k) for k in ("glut-drop-blitz", "kristallfunkeln") if self.effects.exists(k)]
        everything = self.effects.list()
        library = everything if only is None else [e for e in everything if e["id"] in set(only)]
        presets = {e["id"]: [{"id": p["id"], "name": p["name"]} for p in self.preset_list(e["id"])] for e in library}
        units = segments.build(self.devices, self.settings).units
        return playlist_prompt.build_prompt(wish, library, presets, units, self.groups(), self.settings, examples,
                                            left_out=len(everything) - len(library), song=song)

    def playlist_import(self, text: str) -> dict[str, Any]:
        """KI-Antwort prüfen und als Vorschau liefern. Speichert nichts."""
        library = {e["id"] for e in self.effects.list()}
        presets = {k: set(self.presets.of(k)) for k in library}
        try:
            return playlist_prompt.read_answer(text, library, presets, self._sources_known())
        except ValueError as e:
            raise ConfigError(str(e)) from None

    def playlist_accept(self, data: Any) -> tuple[str, list[str]]:
        """Vorschau übernehmen: neue Effekte in einen Ordner „KI · <Name>“ speichern, dann die Playlist.
        Liefert Playlist-ID und IDs der neuen Effekte."""
        if not isinstance(data, dict) or not isinstance(data.get("playlist"), dict):
            raise ConfigError("Playlist fehlt")
        new = data.get("effects") or []
        pl = data["playlist"]
        # Erst alles prüfen, dann speichern: Effekte gültig, Verweise vollständig
        effects = []
        for item in new:
            if not isinstance(item, dict) or not isinstance(item.get("effect"), dict) or not item.get("key"):
                raise ConfigError("Neuer Effekt ohne key oder effect")
            effects.append((str(item["key"]), self.parse_effect(item["effect"], lenient=False)[0]))
        keys = {k for k, _ in effects}
        library = {e["id"] for e in self.effects.list()}
        try:
            parsed = parse_playlist(pl)
        except ValueError as e:
            raise ConfigError(str(e)) from None
        missing = sorted({r for r, _ in parsed.effect_refs() if r not in keys and r not in library})
        if missing:
            raise ConfigError(f"Effekt {', '.join(missing)} gibt es nicht")
        mapping: dict[str, str] = {}
        for key, eff in effects:
            with self._lock:
                mapping[key] = self.effects.save(eff)
            self.engine.update_effect(mapping[key], self._variants(mapping[key]))
        if mapping:
            self._file_new_effects(f"KI · {parsed.name}", list(mapping.values()))
            self._notify("effects")

        def remap(obj: dict) -> dict:
            out = {**obj, "effect": mapping.get(obj["effect"], obj["effect"])}
            if isinstance(obj.get("variants"), list):
                out["variants"] = [remap(v) for v in obj["variants"]]
            return out
        pl = {**pl, "entries": [{**remap(e), "cues": {s: remap(c) for s, c in (e.get("cues") or {}).items()}}
                                for e in pl["entries"]]}
        key, _ = self.save_playlist(pl)
        return key, list(mapping.values())

    def _file_new_effects(self, name: str, keys: list[str]) -> None:
        """Neue Effekte in einen eigenen Ordner auf oberster Ebene legen."""
        layout = self.effect_folders()
        items = [it for it in layout.items if not (isinstance(it, str) and it in keys)]
        folder = fx_folders.Folder(id=fx_folders.new_folder_id(), name=name[:40], items=keys)
        new = fx_folders.Layout(items=[*items, folder])
        with self._lock:
            self.store.write_json(fx_folders.FILE, fx_folders.dump(new), f"Ordner {name} angelegt")

    def _player_step(self, what: str, index: int | None = None) -> None:
        if not self.player.active:
            raise ConfigError("Keine Playlist läuft")
        bar, _, _ = self._music_position()
        if what == "next":
            self.player.next(bar)
        elif what == "prev":
            self.player.prev(bar)
        elif what == "restart_song":
            self.player.restart_song(bar)
        elif what == "skip_segment":
            self.player.skip_segment(bar)
        else:
            try:
                self.player.goto(int(index or 0), bar)
            except ValueError as e:
                raise ConfigError(str(e)) from None
        self._notify("runtime")

    # ---------- Effekt-Pads der Szene ----------

    def _pad_units(self) -> list[str]:
        """Geräte (bzw. Segmente), die ein Effekt-Pad trifft: die in der Live-Ansicht gewählten Gruppen, sonst alle.
        Pro Gerät zugewiesen, damit nichts Spezielleres aus der Szene (Gruppe, Gerät) darüber gewinnt."""
        chosen = set((self.engine.snapshot().get("live") or {}).get("hold_groups") or [])
        units = segments.build(self.devices, self.settings).units
        return [u.id for u in units if not chosen or chosen & set(u.groups)]

    def press_pad(self, slot: int, on: bool = True, level: float = 1.0) -> None:
        if not self.active_scene:
            raise ConfigError("Keine Szene aktiv, Effekt-Pads gehören zur Szene")
        scene = self.scenes.get(self.active_scene)
        if not 1 <= slot <= len(scene.pads) or scene.pads[slot - 1] is None:
            raise ConfigError(f"Effekt-Pad {slot} ist in „{scene.name}“ nicht belegt")
        pad = scene.pads[slot - 1]
        with self._pad_lock:
            active = slot in self._pads
            if pad.mode == "hold":
                if on and not active:
                    self._pad_on(slot, pad, level)
                elif not on and active:
                    self._overlay_release(slot)
            elif on:   # Umschalten und Setzen: nochmal tippen beendet das Pad, darunter läuft wieder, was vorher lief
                if active:
                    self._overlay_release(slot)
                else:
                    self._pad_on(slot, pad, level)
                    if pad.mode == "set":   # Setzen bleibt, bis ein anderes Pad, eine Szene oder Stopp kommt
                        self.scene_modified = True
        self._runtime_changed()

    def press_effect(self, effect_id: str, preset: str | None = None, toggle: bool = False) -> list[str]:
        """Live-Ansicht: Effekt aus der Bibliothek direkt auf das Ziel (gewählte Gruppen, sonst alle) setzen.
        Wirkt wie ein Effekt-Pad „Setzen“, braucht aber keine Szene. Liefert die getroffenen Einheiten.
        toggle: läuft genau dieser Effekt schon auf dem Ziel, wird er dort beendet (nochmal antippen = aus)."""
        effect = self.effect_variant(effect_id, preset or None)   # wirft, bevor etwas umgeschaltet ist
        spec = {"effect": effect_id, **({"preset": preset} if preset else {})}
        key = f"fx:{effect_id}:{preset or ''}"
        with self._pad_lock:
            units = self._pad_units()
            if not units:
                raise ConfigError("Keine Geräte im gewählten Ziel")
            everything = not (self.engine.snapshot().get("live") or {}).get("hold_groups")
            if toggle:
                info = self._pads.get(key)
                if info and set(units) & set(info["prev"]):
                    self._overlay_release(key, units)
                    self._mark_modified()
                    self._runtime_changed()
                    return []
                if everything and self._runs(effect_id, preset or None):
                    self._stop_matching(effect_id, preset or "")
                    self._runtime_changed()
                    return []
            self._overlay_on(key, spec, effect, units, take_all=everything)
            self._mark_modified()
        self._runtime_changed()
        return units

    def _mark_modified(self) -> None:
        if self.active_scene:
            self.scene_modified = True

    def _runs(self, effect_id: str, preset: str | None) -> bool:
        """Läuft dieser Effekt (genau diese Variante, None = ohne Preset) gerade irgendwo?"""
        self.engine.sync()
        return any(isinstance(a, dict) and a.get("effect") == effect_id and (a.get("preset") or None) == preset
                   for a in (self.engine.runtime_state().get("assignments") or {}).values())

    @staticmethod
    def _is_unit(target: str) -> bool:
        return target != "*" and not target.startswith("group:")

    def _pad_release_units(self, units: list[str], take_all: bool = False) -> dict[str, Any]:
        """Aktive Pads auf diesen Einheiten ablösen. Liefert deren Ausgangszustand, der weiter gilt.
        take_all: das Neue deckt alle Geräte ab, also auch „*“ und Gruppen übernehmen, die ein Pad beiseitegelegt hat."""
        prev: dict[str, Any] = {}
        for s, info in list(self._pads.items()):
            for u in [u for u in info["prev"] if u in units or take_all]:
                prev[u] = info["prev"].pop(u)
            if not info["prev"]:
                del self._pads[s]
        return prev

    def _overlay_on(self, key: int | str, spec: dict[str, Any], effect: Effect, units: list[str],
                    take_all: bool = False) -> None:
        """Effekt pro Einheit über das Bisherige legen und merken, was darunter lag.
        take_all: trifft alle Geräte, Zuweisungen auf „*“ und Gruppen sind dann verdeckt und kommen beiseite."""
        self.engine.sync()
        current = self.engine.runtime_state().get("assignments") or {}
        prev = self._pad_release_units(units, take_all)
        for u in units:
            prev.setdefault(u, current.get(u))   # None = vorher nichts direkt auf diesem Gerät
            self.engine.assign(u, spec, effect)
        if take_all:
            for target, old in current.items():
                if target not in units:
                    prev.setdefault(target, old)
                    self.engine.unassign(target)
        same = self._pads.get(key)   # derselbe Effekt läuft schon auf anderen Geräten: deren Ausgangszustand behalten
        if same:
            for t, old in same["prev"].items():
                prev.setdefault(t, old)
        if units:
            self._pads[key] = {"spec": spec, "prev": prev}

    def _pad_on(self, slot: int, pad, level: float = 1.0) -> None:
        units = self._pad_units()
        effect = _scaled(self.effect_variant(pad.effect, pad.preset), level)   # wirft, bevor etwas umgeschaltet ist
        spec = {"effect": pad.effect, **({"preset": pad.preset} if pad.preset else {})}
        self._overlay_on(slot, spec, effect, units)

    def _restore(self, target: str, spec: dict[str, Any] | None) -> None:
        if spec is None:
            self.engine.unassign(target)
            return
        try:
            self.engine.assign(target, spec, self.resolve_spec(spec))
        except (ConfigError, NotFound, EffectNotFound, EffectError):
            self.engine.unassign(target)

    def _overlay_release(self, key: int | str, units: list[str] | None = None) -> None:
        """Pad oder Live-Effekt beenden (units: nur auf diesen Einheiten): darunter läuft wieder, was vorher lief.
        „*“ und Gruppen kommen sofort zurück, Einheiten, auf denen es weiterläuft, gewinnen ohnehin darüber."""
        info = self._pads.get(key)
        if not info:
            return
        for t in [t for t in info["prev"] if not self._is_unit(t) or units is None or t in units]:
            self._restore(t, info["prev"].pop(t))
        if not any(self._is_unit(t) for t in info["prev"]):
            for t in list(info["prev"]):
                self._restore(t, info["prev"].pop(t))
            del self._pads[key]

    def _stop_matching(self, effect_id: str | None, preset: str | None = None, target: str | None = None) -> None:
        """Effekt (preset None = jede Variante, "" = ohne Preset) bzw. alles auf einem Ziel beenden.
        Pads und Live-Effekte holen dabei zurück, was darunter lief. Kommt danach nicht wieder."""
        def hit(t: str, spec: Any) -> bool:
            if target is not None:
                return t == target
            return (isinstance(spec, dict) and spec.get("effect") == effect_id
                    and (preset is None or (spec.get("preset") or "") == preset))

        for key, info in list(self._pads.items()):   # Beiseitegelegtes, das dazu passt, nicht zurückholen
            for t, spec in info["prev"].items():
                if hit(t, spec):
                    info["prev"][t] = None
        if target is None:
            for key, info in list(self._pads.items()):
                if hit("", info.get("spec")):
                    self._overlay_release(key)
        self.engine.sync()
        for t, spec in (self.engine.runtime_state().get("assignments") or {}).items():
            if hit(t, spec):
                self.engine.unassign(t)

    def stop_effects(self, effect_id: str | None = None, preset: str | None = None, target: str | None = None) -> None:
        """Laufende Effekte beenden. Ohne Angabe alles: Lampen blenden kurz aus, Pads, Playlist und Raumlicht enden.
        effect_id: nur dieser Effekt (preset None = jede Variante, "" = ohne Preset). target: was auf diesem Ziel liegt."""
        with self._pad_lock:
            if effect_id is None and target is None:
                self.player.stop()
                self._pads.clear()
                self._room = None
                self.engine.set_assignments({}, STOP_FADE_S)
                self.engine.set_freeze(False)
                self.active_scene, self.scene_modified = None, False
            else:
                if effect_id is not None and not self.effects.exists(effect_id) and target is None:
                    raise ConfigError(f"Effekt '{effect_id}' gibt es nicht")
                self._stop_matching(effect_id, preset, target)
                self._mark_modified()
        self._runtime_changed()

    # ---------- Raumlicht ----------

    def _room_effect(self) -> tuple[str, Effect]:
        key = self.settings.live.room_effect
        for k in (key, "raumlicht"):
            try:
                return k, self.effects.get(k)
            except EffectNotFound:
                continue
        raise ConfigError(f"Raumlicht-Effekt '{key}' gibt es nicht")

    def room_on(self) -> bool:
        """Raumlicht läuft: der eingestellte Effekt liegt auf allen Geräten („*“)."""
        a = (self.engine.runtime_state().get("assignments") or {}).get("*")
        return isinstance(a, dict) and a.get("effect") == self.settings.live.room_effect and not a.get("preset")

    def set_room_light(self, on: bool) -> None:
        """Angenehmes Raumlicht über alles legen (an) oder zurück zu dem, was davor lief (aus). Weich überblendet."""
        with self._pad_lock:
            self.engine.sync()
            if on == self.room_on():
                return
            if on:
                key, effect = self._room_effect()
                self._room = {"assignments": dict(self.engine.runtime_state().get("assignments") or {}),
                              "pads": copy.deepcopy(self._pads), "scene": self.active_scene,
                              "modified": self.scene_modified}
                self.player.stop()   # sonst schaltet die Playlist gleich den nächsten Effekt drüber
                self._pads.clear()
                self.engine.set_assignments({"*": ({"effect": key}, effect)}, ROOM_FADE_S)
                self.engine.set_blackout(False)
                self.engine.set_freeze(False)
                self.active_scene, self.scene_modified = None, False
            else:
                before, self._room = self._room, None
                if before is None:   # z. B. nach einem Neustart: dann einfach aus
                    self._stop_matching(self.settings.live.room_effect, "")
                else:
                    restored: dict[str, tuple[dict, Effect]] = {}
                    for t, spec in before["assignments"].items():
                        try:
                            restored[t] = (spec, self.resolve_spec(spec))
                        except (ConfigError, EffectError, EffectNotFound, NotFound):
                            pass
                    self.engine.set_assignments(restored, ROOM_FADE_S)
                    self._pads = before["pads"]
                    self.active_scene, self.scene_modified = before["scene"], before["modified"]
                    if self.active_scene and not self.scenes.exists(self.active_scene):
                        self.active_scene, self.scene_modified = None, False
        self._runtime_changed()

    def active_pads(self) -> list[int]:
        with self._pad_lock:
            return sorted(k for k in self._pads if isinstance(k, int))

    def _parse_scene(self, data: Any) -> Scene:
        try:
            return Scene.model_validate(data)
        except ValidationError as e:
            raise ConfigError(_validation_message(e)) from e

    def save_scene(self, data: dict[str, Any], scene_id: str | None = None) -> tuple[str, Scene]:
        scene = self._parse_scene(data)
        used = [*scene.entries, *[p for p in scene.pads if p]]
        missing = sorted({e.effect for e in used if not self.effects.exists(e.effect)})
        if missing:
            raise ConfigError(f"Effekt {', '.join(missing)} gibt es nicht")
        bad = [f"{e.preset} ({e.effect})" for e in used if e.preset and not self.presets.exists(e.effect, e.preset)]
        if bad:
            raise ConfigError(f"Preset {', '.join(bad)} gibt es nicht")
        if scene_id is not None:
            self.scenes.get(scene_id)
        with self._lock:
            key = self.scenes.save(scene, scene_id)
        if key == self.active_scene:  # aktive Szene geändert: gleich übernehmen
            self.activate_scene(key, fade_s=0.5)
        self.midi.ensure_scene_notes([s["id"] for s in self.scenes.list()])
        self._notify("scenes")
        return key, scene

    def delete_scene(self, scene_id: str) -> None:
        with self._lock:
            self.scenes.delete(scene_id)
        if self.active_scene == scene_id:
            self.active_scene = None
        self.midi.ensure_scene_notes([s["id"] for s in self.scenes.list()])
        self._notify("scenes")

    def capture_scene(self) -> tuple[dict[str, Any], list[str]]:
        """Aktuelle Zuweisungen als Szenen-Entwurf. Ungespeicherte Editor-Stände lassen sich nicht übernehmen."""
        entries, warnings = [], []
        self.engine.sync()
        for target, spec in (self.engine.runtime_state().get("assignments") or {}).items():
            if isinstance(spec.get("effect"), str):
                entries.append(SceneEntry(target=target, effect=spec["effect"], preset=spec.get("preset"))
                               .model_dump(exclude_none=True))
            else:
                warnings.append(f"{target}: ungespeicherter Effekt aus dem Editor, erst in der Bibliothek speichern")
        return {"name": "Neue Szene", "fade_s": 2.0, "entries": entries}, warnings

    # ---------- Raum ----------

    def layout(self, device: Device) -> dict[str, Any]:
        local, u = geometry.local_layout(device, self.settings)
        return {"local": [[round(float(c), 4) for c in p] for p in local], "u": [round(float(x), 4) for x in u]}

    def preview_layout(self, dev_id: str, geometry_data: dict[str, Any]) -> dict[str, Any]:
        dev = self.get_device(dev_id)
        try:
            g = Geometry.model_validate({**dev.geometry.model_dump(mode="json"), **geometry_data})
        except ValidationError as e:
            raise ConfigError(_validation_message(e)) from e
        return self.layout(dev.model_copy(update={"geometry": g}))

    def update_geometries(self, changes: dict[str, dict[str, Any]]) -> None:
        """Positionen mehrerer Geräte auf einmal speichern (ein Commit)."""
        with self._lock:
            new = []
            for d in self.devices:
                if d.id in changes:
                    try:
                        g = Geometry.model_validate({**d.geometry.model_dump(mode="json"), **changes[d.id]})
                    except ValidationError as e:
                        raise ConfigError(f"{d.id}: {_validation_message(e)}") from e
                    d = d.model_copy(update={"geometry": g})
                new.append(d)
            unknown = set(changes) - {d.id for d in self.devices}
            if unknown:
                raise NotFound(f"Gerät {', '.join(sorted(unknown))} gibt es nicht")
            self.devices = self._placed(new)
            self._apply(f"Positionen geändert ({', '.join(sorted(changes))})", "devices")

    def _placed(self, devices: list[Device], settings: Settings | None = None) -> list[Device]:
        """Montierte Geräte an ihre Fläche setzen (Position/Drehung aus Wand, Decke, Boden)."""
        s = settings or self.settings
        return [geometry.place(d, s) for d in devices]

    # ---------- Zustand für die Oberfläche ----------

    def state(self) -> dict[str, Any]:
        with self._lock:
            rig = segments.build(self.devices, self.settings)
            units = {u.id: u for u in rig.units}
            by_id = {d.id: d for d in self.devices}

            def entry(d: Device) -> dict[str, Any]:
                eff = units.get(d.id, d)
                ctrl = by_id.get(d.controller or "", d)
                return {**d.model_dump(mode="json"),
                        "limit_a": device_limit_a(ctrl, self.settings),
                        "brightness_cap": device_max_brightness(eff, self.settings),
                        "gain": device_color_gain(eff, self.settings),
                        "segments": rig.covers(d.id) if d.id in rig.parts else [],
                        "layout": self.layout(d)}
            return {
                "settings": self.settings.model_dump(mode="json"),
                "devices": [entry(d) for d in self.devices],
                "psus": [{**p.model_dump(mode="json"), "budget_a": p.budget_a} for p in self.psus],
                "effects": self.effect_list(),
                "effect_folders": fx_folders.dump(self.effect_folders()),
                "scenes": self.scenes.list(),
                "playlists": self.playlists.list(),
                "effect_errors": self.effects.errors,
                "actions": self.actions.catalog(),
                "git": self.store.git_enabled,
                "git_problem": self.store.git_problem(),
                "data_problem": self.store.data_problem,
                "data_dir": str(self.store.path),
                "subnet_guess": discovery.local_subnet_guess(),
                "live": self.live(),
            }

    def live_panel(self) -> dict[str, Any]:
        """Was die Live-Ansicht zum Aufbauen braucht: Szenen mit Farbe und Fadern, sonst nichts Internes."""
        used: dict[str, list[int]] = {e["id"]: e["faders"] for e in self.effects.list()}

        def faders(entry: dict[str, Any]) -> list[int]:
            if entry.get("preset"):   # ein Preset kann Fader-Modulationen ändern
                try:
                    return faders_used(self.effect_variant(entry["effect"], entry["preset"]))
                except (ConfigError, NotFound, EffectNotFound):
                    pass
            return used.get(entry["effect"], [])
        scenes = []
        names = {e["id"]: e["name"] for e in self.effects.list()}
        for s in self.scenes.list():
            idx = sorted({i for e in s["entries"] for i in faders(e)}
                         | {i + 1 for i, name in enumerate(s["faders"]) if name})
            pads = [None if p is None else {"slot": i + 1, "mode": p["mode"],
                                            "label": p.get("name") or names.get(p["effect"], p["effect"])}
                    for i, p in enumerate(s.get("pads") or [])]
            scenes.append({"id": s["id"], "name": s["name"], "description": s["description"], "color": s["color"],
                           "faders": [{"index": i, "name": (s["faders"][i - 1] if i <= len(s["faders"]) else "")
                                       or f"Fader {i}"} for i in idx], "pads": pads})
        playlists = [{"id": p["id"], "name": p["name"], "color": p["color"], "count": len(p["entries"]),
                      "genre": p["genre"], "genre_label": GENRES[p["genre"]][0],
                      "entries": [e.get("name") or self._effect_label(e["effect"]) for e in p["entries"]]}
                     for p in self.playlists.list()]
        return {"scenes": scenes, "groups": self.groups(), "strobe_effect": self.settings.live.strobe_effect,
                "playlists": playlists,
                "effects": self._live_effects()}

    def _live_effects(self) -> list[dict[str, Any]]:
        """Bibliothek für die Live-Ansicht: in der Reihenfolge der Ordner, mit Ordnerpfad und Presets."""
        info = {e["id"]: e for e in self.effects.list()}
        out: list[dict[str, Any]] = []

        def walk(items: list, path: list[str]) -> None:
            for it in items:
                if isinstance(it, str):
                    e = info.get(it)
                    if e is None:
                        continue
                    presets = [{"id": pid, "name": p.name} for pid, p in self.presets.of(it).items()]
                    out.append({"id": it, "name": e["name"], "folder": " › ".join(path), "tags": e["tags"],
                                "audio": e["audio"], "presets": presets})
                else:
                    walk(it.items, [*path, it.name])

        walk(self.effect_folders().items, [])
        return out

    def _strobe_effect(self) -> tuple[str, Effect]:
        key = self.settings.live.strobe_effect
        try:
            return key, self.effects.get(key)
        except EffectNotFound:
            try:
                return "strobo", self.effects.get("strobo")
            except EffectNotFound:
                raise ActionError(f"Strobo-Effekt '{key}' gibt es nicht") from None

    def live(self) -> dict[str, Any]:
        return {"engine": self.engine.snapshot(), "devices": self.monitor.status(), "audio": self.audio.status(),
                "scene": {"active": self.active_scene, "modified": self.scene_modified, "pads": self.active_pads()},
                "room": {"on": self.room_on(), "effect": self.settings.live.room_effect},
                "playlist": self.player.status(),
                "calibration": None if self.calibration is None else
                {k: v for k, v in self.calibration.items() if k != "backup"}}

    # ---------- Aktionen ----------

    def _register_actions(self) -> None:
        reg = self.actions
        eng = self.engine

        @reg.register("master.set", "Master-Helligkeit", "fader",
                      {"value": {"type": "float", "min": 0.0, "max": 1.0}})
        def _master(value: float):
            eng.set_master(float(value))

        @reg.register("blackout.set", "Blackout an/aus", "toggle", {"on": {"type": "bool"}})
        def _blackout(on: bool):
            eng.set_blackout(bool(on))

        @reg.register("blackout.toggle", "Blackout umschalten", "button")
        def _blackout_toggle():
            eng.toggle_blackout()

        @reg.register("output.set", "Ausgabe an Geräte an/aus", "toggle", {"on": {"type": "bool"}})
        def _output(on: bool):
            eng.set_output(bool(on))

        @reg.register("effect.assign", "Effekt zuweisen", "command", {
            "target": {"type": "str", "default": "*"},
            "effect": {"type": "str"},
            "preset": {"type": "str", "default": None},
        })
        def _assign(target: str, effect: str, preset: str | None):
            self.assign_effect(target, effect, preset)

        @reg.register("effect.unassign", "Zuweisung entfernen", "command", {"target": {"type": "str"}})
        def _unassign(target: str):
            eng.unassign(target)

        au = self.audio

        @reg.register("scene.activate", "Szene aktivieren", "button", {
            "scene": {"type": "str"}, "fade": {"type": "float", "default": None, "min": 0, "max": 60}})
        def _scene(scene: str, fade):
            self.activate_scene(scene, fade)

        @reg.register("pad.press", "Effekt-Pad der Szene", "button", {
            "slot": {"type": "int", "min": 1, "max": 8}, "on": {"type": "bool", "default": True},
            "level": {"type": "float", "default": 1.0, "min": 0.0, "max": 1.0}})
        def _pad(slot: int, on: bool, level: float):
            self.press_pad(int(slot), bool(on), _level(level))

        @reg.register("live.effect", "Effekt aus der Bibliothek setzen (auf Ziel)", "button", {
            "effect": {"type": "str"}, "preset": {"type": "str", "default": None}})
        def _live_effect(effect: str, preset):
            self.press_effect(str(effect), str(preset) if preset else None)

        @reg.register("live.effect_toggle", "Effekt aus der Bibliothek an/aus (auf Ziel)", "button", {
            "effect": {"type": "str"}, "preset": {"type": "str", "default": None}})
        def _live_effect_toggle(effect: str, preset):
            self.press_effect(str(effect), str(preset) if preset else None, toggle=True)

        @reg.register("live.stop", "Laufende Effekte beenden (ohne Angabe: alles)", "button", {
            "effect": {"type": "str", "default": None}, "preset": {"type": "str", "default": None},
            "target": {"type": "str", "default": None}})
        def _live_stop(effect, preset, target):
            self.stop_effects(str(effect) if effect else None, None if preset is None else str(preset),
                              str(target) if target else None)

        @reg.register("room.set", "Raumlicht an/aus", "toggle", {"on": {"type": "bool"}})
        def _room_set(on: bool):
            self.set_room_light(bool(on))

        @reg.register("room.toggle", "Raumlicht umschalten", "button")
        def _room_toggle():
            with self._pad_lock:
                eng.sync()
                self.set_room_light(not self.room_on())

        @reg.register("playlist.start", "Playlist starten", "button", {
            "playlist": {"type": "str"}, "index": {"type": "int", "default": 0, "min": 0, "max": 63}})
        def _pl_start(playlist: str, index: int):
            self.start_playlist(str(playlist), int(index))

        @reg.register("playlist.next", "Playlist: nächster Eintrag", "button")
        def _pl_next():
            self._player_step("next")

        @reg.register("playlist.prev", "Playlist: voriger Eintrag", "button")
        def _pl_prev():
            self._player_step("prev")

        @reg.register("playlist.goto", "Playlist: zu Eintrag springen", "command", {
            "index": {"type": "int", "min": 0, "max": 63}})
        def _pl_goto(index: int):
            self._player_step("goto", int(index))

        @reg.register("playlist.restart_song", "Playlist: Song-Aufbau ab jetzt (Takt 1)", "button")
        def _pl_restart_song():
            self._player_step("restart_song")

        @reg.register("playlist.skip_segment", "Playlist: nächster Song-Teil", "button")
        def _pl_skip_segment():
            self._player_step("skip_segment")

        @reg.register("playlist.stop", "Playlist anhalten (Licht bleibt)", "button")
        def _pl_stop():
            self.player.stop()

        @reg.register("tempo.tap", "Tap-Tempo", "button")
        def _tap():
            au.tap()

        @reg.register("tempo.auto", "Tempo automatisch erkennen", "button")
        def _tempo_auto():
            au.auto_tempo()

        @reg.register("tempo.set", "Tempo setzen (BPM)", "fader", {"bpm": {"type": "float", "min": 40, "max": 300}})
        def _tempo_set(bpm: float):
            au.set_bpm(bpm)

        @reg.register("fader.set", "Fader (Modulationsquelle)", "fader", {
            "index": {"type": "int", "min": 1, "max": 4}, "value": {"type": "float", "min": 0, "max": 1}})
        def _fader(index: int, value: float):
            au.set_fader(int(index), float(value))

        @reg.register("audio.live", "Live-Eingang an/aus", "toggle", {"on": {"type": "bool"}})
        def _live(on: bool):
            au.start_live() if on else au.stop_source()

        @reg.register("audio.play", "Wiedergabe an/aus", "toggle", {"on": {"type": "bool"}})
        def _play(on: bool):
            au.play(bool(on))

        @reg.register("audio.toggle", "Wiedergabe umschalten", "button")
        def _toggle():
            au.play(not au._player().playing)

        @reg.register("audio.seek", "Spulen", "command", {"t": {"type": "float"}})
        def _seek(t: float):
            au.seek(float(t))

        @reg.register("audio.loop", "Schleife setzen/aufheben", "command", {
            "start": {"type": "float", "default": None}, "end": {"type": "float", "default": None}})
        def _loop(start, end):
            au.set_loop(start, end)

        @reg.register("audio.next_drop", "Zum nächsten Drop (4 Takte davor)", "button")
        def _next_drop():
            if au.jump_to_next_drop() is None:
                raise AudioError("Kein Drop in der Analyse gefunden")

        @reg.register("audio.record", "Aufnahme an/aus", "toggle", {"on": {"type": "bool"}})
        def _record(on: bool):
            au.start_recording() if on else au.stop_recording()

        @reg.register("live.flash", "Flash (halten)", "button", {
            "on": {"type": "bool", "default": True}, "level": {"type": "float", "default": 1.0, "min": 0.0, "max": 1.0}})
        def _flash(on: bool, level: float):
            eng.set_flash(bool(on), _level(level))

        @reg.register("live.strobe", "Strobo (halten)", "button", {
            "on": {"type": "bool", "default": True}, "level": {"type": "float", "default": 1.0, "min": 0.0, "max": 1.0}})
        def _strobe(on: bool, level: float):
            if on:
                key, effect = self._strobe_effect()
                eng.set_strobe(True, key, effect, _level(level))
            else:
                eng.set_strobe(False)

        @reg.register("live.freeze", "Bild einfrieren an/aus", "toggle", {"on": {"type": "bool"}})
        def _freeze(on: bool):
            eng.set_freeze(bool(on))

        @reg.register("live.freeze_toggle", "Bild einfrieren umschalten", "button")
        def _freeze_toggle():
            eng.toggle_freeze()

        @reg.register("group.set", "Gruppe an/aus", "toggle", {"group": {"type": "str"}, "on": {"type": "bool"}})
        def _group(group: str, on: bool):
            eng.set_group(str(group), bool(on))

        @reg.register("group.toggle", "Gruppe umschalten", "button", {"group": {"type": "str"}})
        def _group_toggle(group: str):
            eng.toggle_group(str(group))

        @reg.register("live.hold_groups", "Flash/Strobo nur auf Gruppen", "command", {"groups": {"type": "list", "default": []}})
        def _hold_groups(groups):
            if not isinstance(groups, list):
                raise ValueError("groups: Liste erwartet")
            eng.set_hold_groups([str(g) for g in groups])

        @reg.register("device.identify", "Gerät identifizieren (blinkt)", "command", {
            "device": {"type": "str"},
            "seconds": {"type": "float", "default": 5.0, "min": 1.0, "max": 60.0},
        })
        def _identify(device: str, seconds: float):
            self.get_device(device)
            eng.identify(device, min(60.0, max(1.0, float(seconds))))
