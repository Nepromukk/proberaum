"""Gemeinsamer Kern: hält Konfiguration, Render-Schleife, Überwachung und Aktionen zusammen.

Browser (und später MIDI) sprechen nur mit dem Kern. Der Kern prüft, speichert
(mit Git-Commit) und reicht Änderungen an die Render-Schleife weiter.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from . import discovery, testeffects
from .actions import ActionRegistry
from .datastore import DataStore
from .engine import Engine
from .models import Device, Psu, Settings, device_limit_a, device_max_brightness
from .monitor import DeviceMonitor
from .naming import parse_with_settings

log = logging.getLogger(__name__)


class ConfigError(Exception):
    """Ungültige Eingabe. Die Meldung ist für Menschen gedacht."""


class NotFound(KeyError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "nicht gefunden"


def _validation_message(e: ValidationError) -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err["loc"])
        parts.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return "; ".join(parts)


class Core:
    def __init__(self, data_dir: Path, use_git: bool = True):
        self.store = DataStore(data_dir, use_git=use_git)
        self.settings: Settings = self.store.load_settings()
        self.devices: list[Device] = self.store.load_devices()
        self.psus: list[Psu] = self.store.load_psus()
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str], None]] = []

        self.monitor = DeviceMonitor(self.settings.status_interval_s)
        self.monitor.set_devices(self.devices)
        self.engine = Engine(self.settings, self.devices, self.psus,
                             resolve=self.monitor.addr, runtime=self.store.load_runtime())
        self.actions = ActionRegistry()
        self._register_actions()
        self.actions.on_run(lambda name, params: self._runtime_changed())

        self._runtime_dirty = threading.Event()
        self._stop = threading.Event()
        self._saver = threading.Thread(target=self._save_runtime_loop, name="runtime-saver", daemon=True)

    # ---------- Lebenszyklus ----------

    def start(self) -> None:
        self.monitor.start()
        self.engine.start()
        self._saver.start()

    def stop(self) -> None:
        self._stop.set()
        self._runtime_dirty.set()
        self._saver.join(timeout=3)
        self.engine.stop()
        self.monitor.stop()
        self.store.save_runtime(self.engine.runtime_state())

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

    def _save_runtime_loop(self) -> None:
        # Fader-Bewegungen erzeugen viele Änderungen: höchstens alle 2 s speichern
        while not self._stop.is_set():
            self._runtime_dirty.wait()
            if self._stop.is_set():
                return
            self._stop.wait(2.0)
            self._runtime_dirty.clear()
            try:
                self.store.save_runtime(self.engine.runtime_state())
            except OSError as e:
                log.warning("runtime.json nicht gespeichert: %s", e)

    def _apply(self, message: str, what: str) -> None:
        """Nach jeder Konfigurationsänderung: speichern, weiterreichen, melden."""
        if what == "devices":
            self.store.save_devices(self.devices, message)
            self.monitor.set_devices(self.devices)
        elif what == "psus":
            self.store.save_psus(self.psus, message)
        elif what == "settings":
            self.store.save_settings(self.settings, message)
            self.monitor.interval_s = self.settings.status_interval_s
        self.engine.set_config(self.settings, self.devices, self.psus)
        self._notify("config")

    # ---------- Geräte ----------

    def get_device(self, dev_id: str) -> Device:
        for d in self.devices:
            if d.id == dev_id:
                return d
        raise NotFound(f"Gerät '{dev_id}' gibt es nicht")

    def _validate_device(self, data: dict[str, Any], replacing: str | None = None) -> Device:
        try:
            dev = Device.model_validate(data)
        except ValidationError as e:
            raise ConfigError(_validation_message(e)) from e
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
            dev = self._validate_device(data)
            self.devices = [*self.devices, dev]
            self._apply(f"Gerät {dev.id} hinzugefügt", "devices")
            return dev

    def update_device(self, dev_id: str, changes: dict[str, Any]) -> Device:
        with self._lock:
            old = self.get_device(dev_id)
            dev = self._validate_device({**old.model_dump(mode="json"), **changes}, replacing=dev_id)
            self.devices = [dev if d.id == dev_id else d for d in self.devices]
            msg = f"Gerät {dev_id} geändert" if dev.id == dev_id else f"Gerät {dev_id} → {dev.id}"
            self._apply(msg, "devices")
            return dev

    def delete_device(self, dev_id: str) -> None:
        with self._lock:
            self.get_device(dev_id)
            self.devices = [d for d in self.devices if d.id != dev_id]
            self._apply(f"Gerät {dev_id} entfernt", "devices")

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
                self.monitor.set_devices(self.devices)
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
            self._apply("Einstellungen geändert", "settings")
            return self.settings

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

    # ---------- Zustand für die Oberfläche ----------

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "settings": self.settings.model_dump(mode="json"),
                "devices": [
                    {**d.model_dump(mode="json"),
                     "limit_a": device_limit_a(d, self.settings),
                     "brightness_cap": device_max_brightness(d, self.settings)}
                    for d in self.devices
                ],
                "psus": [{**p.model_dump(mode="json"), "budget_a": p.budget_a} for p in self.psus],
                "effects": testeffects.catalog(),
                "actions": self.actions.catalog(),
                "git": self.store.git_enabled,
                "data_dir": str(self.store.path),
                "subnet_guess": discovery.local_subnet_guess(),
                "live": self.live(),
            }

    def live(self) -> dict[str, Any]:
        return {"engine": self.engine.snapshot(), "devices": self.monitor.status()}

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

        @reg.register("test.set", "Testeffekt setzen", "command", {
            "target": {"type": "str", "default": "*"},
            "effect": {"type": "str"},
            "values": {"type": "dict", "default": {}},
        })
        def _test(target: str, effect: str, values: dict):
            if target != "*" and not target.startswith("group:"):
                self.get_device(target)  # KeyError → Fehlermeldung
            eng.set_effect(target, effect, values)

        @reg.register("device.identify", "Gerät identifizieren (blinkt)", "command", {
            "device": {"type": "str"},
            "seconds": {"type": "float", "default": 5.0, "min": 1.0, "max": 60.0},
        })
        def _identify(device: str, seconds: float):
            self.get_device(device)
            eng.identify(device, min(60.0, max(1.0, float(seconds))))
