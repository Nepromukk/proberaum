"""WLED-Geräte einrichten, nur auf Knopfdruck.

1. Plan: Konfiguration und Presets vom Gerät lesen, mit dem Soll vergleichen.
2. Anwenden: nur die ausgewählten Punkte schreiben, danach erneut lesen und prüfen.

Geändert werden nur Schlüssel, die es in der Konfiguration des Geräts wirklich gibt.
Fehlt einer (andere WLED-Version), wird er als „von Hand prüfen“ gemeldet statt geraten.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any

from . import wled
from .models import Device, Settings, device_limit_a

FX_IDS = {"solid": 0, "breathe": 2}   # WLED-Effektnummern
PRESET_NAME = "Lichtsteuerung Ausfall"


@dataclass
class PlanItem:
    key: str
    label: str
    current: Any
    target: Any
    status: str        # "ok" | "change" | "missing"
    hint: str = ""


def _get(d: dict, path: str) -> tuple[bool, Any]:
    cur: Any = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def _patch(path: str, value: Any) -> dict:
    out: Any = value
    for part in reversed(path.split(".")):
        out = {part: out}
    return out


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _rgb(hex_color: str) -> list[int]:
    return [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]


def fallback_state(settings: Settings) -> dict:
    s = settings.setup
    return {"on": True, "bri": max(1, round(255 * s.fallback_brightness)),
            "seg": [{"id": 0, "fx": FX_IDS[s.fallback_effect], "sx": 60, "ix": 128,
                     "col": [_rgb(s.fallback_color), [0, 0, 0], [0, 0, 0]]}]}


def fallback_current_ma(device: Device, settings: Settings) -> float:
    s = settings.setup
    rgb = _rgb(s.fallback_color)
    p = settings.power
    return device.pixel_count * (sum(rgb) / 255 * p.ma_per_channel * s.fallback_brightness + p.idle_ma_per_led)


CFG_ITEMS = [
    ("if.live.en", "Realtime-Empfang (UDP/DDP) an", lambda s: True, ""),
    ("if.live.maxbri", "Realtime: Helligkeit immer maximal (das Programm regelt)", lambda s: True, ""),
    ("if.live.no-gc", "Realtime: Gammakorrektur in WLED aus (macht das Programm)", lambda s: True, ""),
    ("if.live.timeout", "Realtime-Timeout (in 100 ms), danach Ausfall-Grundlicht",
     lambda s: round(s.setup.realtime_timeout_s * 10), ""),
    ("wifi.sleep", "WLAN-Schlafmodus aus (sonst 100 ms und mehr Verzögerung)", lambda s: False,
     "Von Hand: Config → WiFi Setup → „Disable WiFi sleep“ anhaken"),
    ("def.ps", "Beim Einschalten Ausfall-Grundlicht laden (Boot-Preset)", lambda s: s.setup.fallback_preset,
     "Von Hand: Config → LED Preferences → „Apply preset at boot“"),
    ("def.on", "Beim Einschalten an", lambda s: True, ""),
]


def plan(device: Device, settings: Settings) -> dict:
    host, port = device.host, device.http_port
    cfg = wled.get_json(host, "/json/cfg", port, timeout=4.0)
    info = wled.get_info(host, port)
    try:
        presets = wled.get_presets(host, port)
    except wled.WledError:
        presets = {}
    items: list[PlanItem] = []
    for key, label, target_fn, hint in CFG_ITEMS:
        target = target_fn(settings)
        found, cur = _get(cfg, key)
        status = "missing" if not found else ("ok" if cur == target else "change")
        items.append(PlanItem(key, label, cur, target, status, hint if status == "missing" else ""))

    pid = str(settings.setup.fallback_preset)
    want = fallback_state(settings)
    have = presets.get(pid) or {}
    have_seg = (have.get("seg") or [{}])[0] if isinstance(have.get("seg"), list) else {}
    same = (have.get("n") == PRESET_NAME and have.get("bri") == want["bri"]
            and have_seg.get("fx") == want["seg"][0]["fx"]
            and (have_seg.get("col") or [None])[0] == want["seg"][0]["col"][0])
    other = bool(have) and have.get("n") not in (None, PRESET_NAME)
    items.append(PlanItem(
        "preset", f"Ausfall-Grundlicht als Preset {pid} speichern",
        have.get("n") or None, f"{PRESET_NAME} ({settings.setup.fallback_effect}, "
                               f"{settings.setup.fallback_color}, {round(settings.setup.fallback_brightness * 100)} %)",
        "ok" if same else "change",
        f"Achtung: überschreibt das vorhandene Preset „{have.get('n')}“" if other else ""))

    warnings = []
    leds = wled.leds_count(info)
    if leds is not None and leds != device.pixel_count:
        warnings.append(f"WLED hat {leds} LEDs eingestellt, das Programm {device.pixel_count}. Bitte angleichen.")
    fb_ma = fallback_current_ma(device, settings)
    limit = device_limit_a(device, settings) * 1000
    if fb_ma > limit:
        warnings.append(f"Ausfall-Grundlicht zieht ca. {fb_ma / 1000:.1f} A, mehr als die Grenze von "
                        f"{limit / 1000:.1f} A. Dabei begrenzt nur WLED selbst: dunkler einstellen.")
    return {"device": device.id, "wled_version": info.get("ver"), "items": [asdict(i) for i in items],
            "warnings": warnings, "fallback_ma": round(fb_ma)}


def apply(device: Device, settings: Settings, keys: list[str]) -> dict:
    host, port = device.host, device.http_port
    current = plan(device, settings)
    todo = {i["key"]: i for i in current["items"] if i["key"] in keys and i["status"] == "change"}
    patch: dict = {}
    for key, item in todo.items():
        if key != "preset":
            patch = _merge(patch, _patch(key, item["target"]))
    done, errors = [], []
    if patch:
        try:
            wled.post_json(host, "/json/cfg", patch, port)
            done += [k for k in todo if k != "preset"]
        except wled.WledError as e:
            errors.append(f"Konfiguration: {e}")
    if "preset" in todo:
        try:
            # Grundlicht als aktuellen Zustand setzen (das zeigt WLED nach dem Realtime-Timeout)
            wled.post_json(host, "/json/state", fallback_state(settings), port)
            time.sleep(0.2)
            wled.post_json(host, "/json/state", {"psave": settings.setup.fallback_preset, "n": PRESET_NAME,
                                                 "ib": True, "sb": True}, port)
            done.append("preset")
        except wled.WledError as e:
            errors.append(f"Preset: {e}")
    time.sleep(0.3)
    after = plan(device, settings)
    still = [i["label"] for i in after["items"] if i["key"] in done and i["status"] != "ok"]
    if still:
        errors.append("Nach dem Schreiben noch nicht wie gewünscht: " + "; ".join(still)
                      + ". Eventuell ist ein Neustart des Geräts nötig.")
    return {"device": device.id, "applied": done, "errors": errors, "plan": after}
