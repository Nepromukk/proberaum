"""„Für Party packen“: alles, was der Party-Player braucht, geprüft in eine einzige Datei schreiben.

Der Player (Ordner player/ im Repo, in Rust) ist ein eigenes, kleines Programm nur für den Abend. Er liest diese
Datei und ändert sie nie. Damit dort wenig schiefgehen kann, passiert die Arbeit hier: Presets sind schon angewendet,
Formeln übersetzt (party_formula.py), Segmente und ihre geerbten Werte aufgelöst, die Stelle jedes Pixels
ausgerechnet, und jeder Effekt ist einmal probeweise gelaufen. Was nicht rechnet, kommt nicht mit und wird gemeldet.

Ändert sich der Aufbau der Datei, FORMAT erhöhen, hier und in player/src/party.rs.
"""

from __future__ import annotations

import json
import math
import zlib
from datetime import datetime
from typing import Any

import numpy as np

from . import __version__, party_formula, segments
from .effects import folders as fx_folders
from .effects.model import SYNC_BARS, Effect, LayerBase
from .effects.modulation import ModContext, field_range
from .effects.render import CompiledEffect
from .geometry import WALLS, _placed, ends, local_layout, run_length
from .models import Device, Psu, Settings, device_color_gain, device_limit_a, device_max_brightness

FORMAT = 1


class PartyError(ValueError):
    pass


# ---------- Effekte ----------

def _mods(obj: Effect | LayerBase) -> list[dict[str, Any]]:
    out = []
    for m in obj.mods:
        lo, hi = field_range(type(obj), m.param)
        out.append({**m.model_dump(mode="json", exclude={"sync"}), "sync": SYNC_BARS.get(m.sync),
                    "min": lo if math.isfinite(lo) else None, "max": hi if math.isfinite(hi) else None,
                    "whole": isinstance(getattr(obj, m.param), int)})
    return out


def _layer(layer: LayerBase, gen: Any) -> dict[str, Any]:
    d = layer.model_dump(mode="json", exclude={"mods", "sync"})
    d.update(sync=SYNC_BARS.get(layer.sync), mods=_mods(layer),
             # Versatz zwischen Geräten: läuft die Ebene überhaupt in einem Durchlauf, und bewegt sie sich?
             cycles=gen.cycle() is not None, moving=bool(hasattr(layer, "speed") and gen.moving))
    if layer.generator == "formula":
        del d["color"], d["bright"]
        d.update(hue=party_formula.translate(layer.color), light=party_formula.translate(layer.bright))
    return d


def pack_effect(effect: Effect) -> dict[str, Any]:
    """Ein Effekt (Preset schon angewendet), einmal probeweise gerechnet. PartyError, wenn das nicht geht."""
    try:
        c = CompiledEffect(effect)
        u = np.linspace(0, 1, 30, dtype=np.float32)
        for k in range(3):
            c.advance(0.016, ModContext(beat_pos=k / 4, triggers=frozenset({"beat", "kick_hit", "drop"}), bpm=174.0))
            if not np.isfinite(c.render(u, 1)).all():
                raise ValueError("Ergebnis ist keine Zahl")
        layers = [_layer(layer, g) for layer, g in zip(effect.layers, c.gens, strict=True)]
    except Exception as e:
        raise PartyError(str(e)) from e
    return {"brightness": effect.brightness, "speed": effect.speed, "spread": effect.spread, "offset": effect.offset,
            "mods": _mods(effect), "layers": layers,
            "lag": {"free": [list(x) for x in sorted(c._free.items())], "beats": c._beats, "sec": c._sec}}


# ---------- Geräte ----------

def _unit(d: Device, settings: Settings) -> dict[str, Any]:
    """Was gerechnet wird: ein Gerät oder ein Segment."""
    _, u = local_layout(d, settings)
    first, last = ends(d, settings)
    m = d.geometry.mount
    room = settings.room
    wall = None
    if m is not None and m.surface in WALLS:
        before = (0.0, room.width_m, room.width_m + room.depth_m, 2 * room.width_m + room.depth_m)
        wall = [before[WALLS.index(m.surface)] + m.along_m, -m.height_m]
    return {"id": d.id, "name": d.name or d.id, "groups": d.groups, "enabled": d.enabled, "kind": d.type or "",
            "seed": zlib.crc32(d.id.encode()) & 0xFFFF, "u": [float(x) for x in u],
            "length": run_length(d, settings), "cap": device_max_brightness(d, settings),
            "gain": list(device_color_gain(d, settings)),
            "first": first.tolist(), "last": last.tolist(), "position": list(d.geometry.position),
            "wall": wall, "placed": _placed(d)}


def pack_devices(settings: Settings, devices: list[Device], psus: list[Psu]) -> dict[str, Any]:
    rig = segments.build(devices, settings)
    known = {p.id for p in psus}
    return {
        "units": [_unit(d, settings) for d in rig.units],
        "controllers": [{
            "id": c.id, "name": c.name or c.id, "host": c.host.strip(), "port": c.ddp_port, "leds": c.pixel_count,
            "enabled": c.enabled, "limit_ma": device_limit_a(c, settings) * 1000.0,
            "psu": c.psu if c.psu in known else None,
            "parts": [{"unit": u, "start": at} for u, at in rig.parts.get(c.id, [(c.id, 0)])],
        } for c in rig.controllers],
        "psus": [{"id": p.id, "budget_ma": p.budget_a * 1000.0} for p in psus],
        "chain": [{"id": c.id, "reverse": c.reverse} for c in settings.chain],
        "perimeter": 2 * (settings.room.width_m + settings.room.depth_m),
    }


# ---------- Datei ----------

def pack(settings: Settings, devices: list[Device], psus: list[Psu],
         effects: list[tuple[str, str, list[tuple[str | None, str, Effect]]]]) -> tuple[dict[str, Any], list[str]]:
    """effects: (Ordner, ID, [(Preset-ID oder None, Name, Effekt)]) in der Reihenfolge der Bibliothek.
    Liefert (Party-Datei, was nicht mitkam)."""
    problems: list[str] = []
    packed = []
    for folder, key, variants in effects:
        out = []
        for pid, name, effect in variants:
            try:
                out.append({"preset": pid, "name": name, **pack_effect(effect)})
            except PartyError as e:
                problems.append(f"Effekt „{name}“ rechnet nicht: {e}" if pid is None else
                                f"Preset „{name}“ von „{variants[0][1]}“ rechnet nicht: {e}")
                if pid is None:
                    break
        if out:
            packed.append({"id": key, "folder": folder, "variants": out})
    if not packed:
        raise PartyError("Es gibt keinen Effekt, der sich packen lässt")
    data = {"format": FORMAT, "program": __version__, "created": datetime.now().isoformat(timespec="seconds"),
            "fps": settings.fps, "gamma": settings.color.gamma,
            "ma_per_channel": settings.power.ma_per_channel, "idle_ma_per_led": settings.power.idle_ma_per_led,
            "bands": [b.id for b in settings.audio.bands],
            **pack_devices(settings, devices, psus), "effects": packed}
    if not any(c["enabled"] for c in data["controllers"]):
        problems.append("Kein Gerät ist eingeschaltet, der Player hätte nichts zu beleuchten")
    json.dumps(data, allow_nan=False)
    return data, problems


def _library(core: Any) -> tuple[list[tuple[str, str, list]], list[str]]:
    """Alle Effekte mit Presets in der Reihenfolge der Bibliothek, dazu was sich nicht laden ließ."""
    out: list[tuple[str, str, list]] = []
    problems = [f"Effekt-Datei „{k}“ ist kaputt: {e}" for k, e in core.effects.errors.items()]

    def walk(items: list, path: str) -> None:
        for it in items:
            if isinstance(it, fx_folders.Folder):
                walk(it.items, f"{path} › {it.name}" if path else it.name)
                continue
            base = core.effects.get(it)
            variants: list[tuple[str | None, str, Effect]] = [(None, base.name, base)]
            for p in core.preset_list(it):
                if p["error"]:
                    problems.append(f"Preset „{p['name']}“ von „{base.name}“ passt nicht mehr: {p['error']}")
                else:
                    variants.append((p["id"], p["name"], core.effect_variant(it, p["id"])))
            out.append((path, it, variants))
    walk(core.effect_folders().items, "")
    return out, problems


def build(core: Any) -> dict[str, Any]:
    """Für den Knopf im Tab System: {"name": Dateiname, "party": Inhalt, "problems": […], Zahlen fürs Anzeigen}."""
    effects, broken = _library(core)
    data, problems = pack(core.settings, core.devices, core.psus, effects)
    return {"name": f"party-{datetime.now():%Y-%m-%d}.json", "party": data, "problems": broken + problems,
            "effects": len(data["effects"]), "presets": sum(len(e["variants"]) - 1 for e in data["effects"]),
            "devices": sum(c["enabled"] for c in data["controllers"])}
