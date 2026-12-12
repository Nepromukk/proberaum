"""Volle WLED-Konfiguration aus dem Programm: lesen, ändern, sichern, wiederherstellen, übertragen.

Alles läuft über WLEDs JSON-Schnittstelle (/json/cfg). Geschrieben wird nur auf Knopfdruck.
Die häufigen Einstellungen stehen als erklärte Felder in FIELDS, alles andere ist über die Rohdaten
erreichbar. Netzwerk (nw, ap, eth) wird beim Wiederherstellen und Übertragen nie geschrieben, damit sich
ein Gerät nicht aus dem WLAN aussperrt.
"""

from __future__ import annotations

import copy
import json
import time
from typing import Any

from . import wled
from .models import Device

# Pfad (Punkte, Zahlen = Listenplatz), Gruppe, Beschriftung, Art, Extras
FIELDS: list[dict[str, Any]] = [
    {"path": "id.name", "group": "Allgemein", "label": "Name in WLED", "type": "text"},
    {"path": "id.mdns", "group": "Allgemein", "label": "mDNS-Name (Adresse name.local)", "type": "text",
     "hint": "Wirkt nach dem Neustart"},
    {"path": "hw.led.total", "group": "LEDs", "label": "LEDs gesamt", "type": "int", "min": 1, "max": 4096,
     "hint": "Sollte zur LED-Zahl im Programm passen"},
    {"path": "hw.led.ins.0.len", "group": "LEDs", "label": "LEDs am ersten Ausgang", "type": "int", "min": 1, "max": 4096},
    {"path": "hw.led.ins.0.pin.0", "group": "LEDs", "label": "Daten-Pin (GPIO)", "type": "int", "min": 0, "max": 48,
     "hint": "ESP8266: GPIO2 (D4) oder GPIO3 (RX) sind am schnellsten"},
    {"path": "hw.led.ins.0.order", "group": "LEDs", "label": "Farbreihenfolge", "type": "select",
     "options": [[0, "GRB"], [1, "RGB"], [2, "BRG"], [3, "RBG"], [4, "BGR"], [5, "GBR"]]},
    {"path": "hw.led.maxpwr", "group": "LEDs", "label": "Strombegrenzung in WLED (mA, 0 = aus)", "type": "int",
     "min": 0, "max": 65000, "hint": "Zweite Sicherung, greift auch im Ausfall-Grundlicht"},
    {"path": "hw.led.ledma", "group": "LEDs", "label": "Strom pro LED (mA)", "type": "int", "min": 0, "max": 255},
    {"path": "def.on", "group": "Beim Einschalten", "label": "Beim Einschalten an", "type": "bool"},
    {"path": "def.bri", "group": "Beim Einschalten", "label": "Helligkeit beim Einschalten (0–255)", "type": "int",
     "min": 0, "max": 255},
    {"path": "def.ps", "group": "Beim Einschalten", "label": "Preset beim Einschalten (0 = keins)", "type": "int",
     "min": 0, "max": 250},
    {"path": "if.live.en", "group": "Realtime (Daten vom Programm)", "label": "Realtime-Empfang an", "type": "bool"},
    {"path": "if.live.timeout", "group": "Realtime (Daten vom Programm)",
     "label": "Timeout (in 100 ms): so lange bleibt das letzte Bild", "type": "int", "min": 1, "max": 650},
    {"path": "if.live.maxbri", "group": "Realtime (Daten vom Programm)", "label": "Helligkeit immer maximal",
     "type": "bool", "hint": "An lassen: das Programm regelt die Helligkeit"},
    {"path": "if.live.no-gc", "group": "Realtime (Daten vom Programm)", "label": "Keine Gammakorrektur in WLED",
     "type": "bool", "hint": "An lassen: das Programm macht Gamma"},
    {"path": "if.live.offset", "group": "Realtime (Daten vom Programm)", "label": "LED-Versatz", "type": "int",
     "min": 0, "max": 4096},
    {"path": "light.scale-bri", "group": "Licht", "label": "Helligkeit skalieren (%)", "type": "int", "min": 1, "max": 255},
    {"path": "light.gc.col", "group": "Licht", "label": "Gamma für Farben (1 = aus)", "type": "float",
     "min": 1, "max": 3, "step": 0.1},
    {"path": "light.gc.bri", "group": "Licht", "label": "Gamma für Helligkeit (1 = aus)", "type": "float",
     "min": 1, "max": 3, "step": 0.1},
    {"path": "light.tr.dur", "group": "Licht", "label": "Übergang (in 100 ms)", "type": "int", "min": 0, "max": 255},
    {"path": "wifi.sleep", "group": "WLAN", "label": "WLAN-Schlafmodus", "type": "bool",
     "hint": "Aus lassen: sonst oft 100 ms und mehr Verzögerung. Wirkt nach dem Neustart"},
]

# Ändert sich etwas darunter, wirkt es meist erst nach einem Neustart des Geräts
REBOOT_PREFIXES = ("hw", "wifi", "nw", "ap", "eth", "id.mdns")
# Nie beim Wiederherstellen/Übertragen schreiben: Netzwerk, sonst sperrt sich das Gerät evtl. aus
NETWORK_KEYS = ("nw", "ap", "eth")
# Was sich auf andere Geräte übertragen lässt (Pins, LED-Zahl, Name bleiben gerätespezifisch)
COPY_PARTS: dict[str, tuple[str, list[str]]] = {
    "realtime": ("Realtime (Timeout, Helligkeit, Gamma)", ["if.live"]),
    "boot": ("Beim Einschalten (an, Helligkeit, Preset)", ["def"]),
    "light": ("Licht (Gamma, Übergang, Skalierung)", ["light"]),
    "power": ("Strombegrenzung (maxpwr, Strom pro LED)", ["hw.led.maxpwr", "hw.led.ledma"]),
    "wifi_sleep": ("WLAN-Schlafmodus", ["wifi.sleep"]),
}
MAX_PATCH_BYTES = 64 * 1024


def _parts(path: str) -> list[str | int]:
    return [int(p) if p.isdigit() else p for p in path.split(".")]


def get_path(data: Any, path: str) -> tuple[bool, Any]:
    cur = data
    for p in _parts(path):
        if isinstance(p, int):
            if not isinstance(cur, list) or p >= len(cur):
                return False, None
        elif not isinstance(cur, dict) or p not in cur:
            return False, None
        cur = cur[p]
    return True, cur


def patch_for(cfg: dict, path: str, value: Any) -> dict:
    """Ein Patch, der nur diesen Wert ändert. Listen (z. B. hw.led.ins) schickt WLED immer ganz,
    deshalb wird die vorhandene Liste kopiert und darin der eine Wert ersetzt."""
    parts = _parts(path)
    for i, p in enumerate(parts):
        if isinstance(p, int):
            head = parts[:i]
            found, lst = get_path(cfg, ".".join(map(str, head)))
            if not found or not isinstance(lst, list):
                raise ValueError(f"{path}: Liste fehlt in der Konfiguration")
            new = copy.deepcopy(lst)
            _set(new, parts[i:], value)
            return _nest(head, new)
    return _nest(parts, value)


def _set(obj: Any, parts: list, value: Any) -> None:
    for p in parts[:-1]:
        obj = obj[p]
    obj[parts[-1]] = value


def _nest(parts: list, value: Any) -> dict:
    out: Any = value
    for p in reversed(parts):
        out = {p: out}
    return out


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def diff(old: Any, new: Any) -> Any:
    """Patch mit allem, was in new anders ist als in old (Listen werden ganz übernommen)."""
    if isinstance(old, dict) and isinstance(new, dict):
        out = {}
        for k, v in new.items():
            if k not in old:
                out[k] = v
            elif old[k] != v:
                out[k] = diff(old[k], v)
        return out
    return new


def needs_reboot(patch: dict) -> bool:
    def walk(d: dict, prefix: str) -> bool:
        for k, v in d.items():
            p = f"{prefix}{k}"
            if any(p == r or p.startswith(r + ".") for r in REBOOT_PREFIXES):
                return True
            if isinstance(v, dict) and walk(v, p + "."):
                return True
        return False
    return walk(patch, "")


def _fields(cfg: dict) -> list[dict]:
    out = []
    for f in FIELDS:
        found, val = get_path(cfg, f["path"])
        if found:
            out.append({**f, "value": val})
    return out


def read(device: Device) -> dict:
    host, port = device.host, device.http_port
    cfg = wled.get_json(host, "/json/cfg", port, timeout=4.0)
    info = wled.get_info(host, port)
    return {"device": device.id, "host": host, "url": f"http://{host}" + ("" if port == 80 else f":{port}"),
            "wled_version": info.get("ver"), "arch": info.get("arch"), "cfg": cfg, "fields": _fields(cfg),
            "copy_parts": {k: v[0] for k, v in COPY_PARTS.items()}}


def check_patch(patch: Any) -> dict:
    if not isinstance(patch, dict) or not patch:
        raise ValueError("Keine Änderungen")
    if len(json.dumps(patch)) > MAX_PATCH_BYTES:
        raise ValueError("Änderung zu groß")
    return patch


def write(device: Device, patch: dict, reboot: bool | None = None) -> dict:
    """reboot: None = nur wenn eine geänderte Einstellung erst nach dem Neustart wirkt."""
    check_patch(patch)
    host, port = device.host, device.http_port
    wled.post_json(host, "/json/cfg", patch, port)
    if reboot is None:
        reboot = needs_reboot(patch)
    rebooted = False
    if reboot:
        time.sleep(0.3)
        wled.post_json(host, "/json/state", {"rb": True}, port, timeout=2.0)
        rebooted = True
    return {"device": device.id, "rebooted": rebooted}


def backup(device: Device) -> dict:
    host, port = device.host, device.http_port
    cfg = wled.get_json(host, "/json/cfg", port, timeout=4.0)
    info = wled.get_info(host, port)
    try:
        presets = wled.get_presets(host, port)
    except wled.WledError:
        presets = {}
    return {"lichtsteuerung_wled_backup": 1, "device": device.id, "wled_version": info.get("ver"),
            "saved": time.strftime("%Y-%m-%dT%H:%M:%S"), "cfg": cfg, "presets": presets}


def without_network(cfg: dict) -> dict:
    return {k: v for k, v in cfg.items() if k not in NETWORK_KEYS}


def restore(device: Device, data: Any, reboot: bool = True) -> dict:
    """Konfiguration aus einer Sicherung zurückschreiben (ohne Netzwerk). Presets bleiben, wie sie sind."""
    if not isinstance(data, dict) or not isinstance(data.get("cfg"), dict):
        raise ValueError("Keine WLED-Sicherung (Feld „cfg“ fehlt)")
    patch = without_network(data["cfg"])
    return write(device, patch, reboot)


def copy_patch(cfg: dict, parts: list[str]) -> dict:
    patch: dict = {}
    for key in parts:
        if key not in COPY_PARTS:
            raise ValueError(f"Unbekannter Teil „{key}“")
        for path in COPY_PARTS[key][1]:
            found, val = get_path(cfg, path)
            if found:
                patch = merge(patch, _nest(_parts(path), val))
    if not patch:
        raise ValueError("In der Quelle gibt es diese Einstellungen nicht")
    return patch
