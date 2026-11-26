"""Segmente: die LEDs an einem Controller (WLED-Gerät) aufteilen, jedes Teil wie ein eigenes Gerät.

Ein Segment ist ein Gerät mit `controller` (ID des WLED-Geräts) und `start` (erste LED, ab 0).
IP, Ports, Netzteil, Stromgrenze und WLED-Einrichtung gehören dem Controller. Raumlage, Typ,
Gruppen, Helligkeitsgrenze, Farbabgleich und Effekt hat jedes Segment selbst.

- Ein aufgeteilter Controller wird nicht mehr selbst gerendert. LEDs ohne Segment bleiben dunkel.
- Gesendet wird weiter ein Bild pro Controller (alle Segmente zusammengesetzt), also kein Paket mehr als vorher.
- Die Stromgrenze des Controllers gilt für alle seine Segmente zusammen.
- Ein Segment erbt vom Controller: dessen Gruppen (zusätzlich zu den eigenen), Helligkeitsgrenze und
  Farbabgleich, solange es selbst (bzw. sein Typ) keine hat. Ein Effekt auf dem Controller gilt für
  alle seine Segmente (die Engine verteilt ihn, siehe Engine._expand).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .geometry import LEDS_PER_M_DEFAULT, WALLS, rotation_matrix, wall_frame
from .models import Device, Geometry, Settings, device_color_gain, device_max_brightness, device_type


@dataclass(frozen=True)
class Rig:
    units: list[Device] = field(default_factory=list)          # gerendert: Segmente (mit geerbten Werten), ungeteilte Geräte
    controllers: list[Device] = field(default_factory=list)    # alle WLED-Geräte, also alles außer Segmenten
    owner: dict[str, str] = field(default_factory=dict)        # Segment-ID → Controller-ID
    parts: dict[str, list[tuple[str, int]]] = field(default_factory=dict)  # aufgeteilter Controller → [(Segment, Start)]

    def covers(self, dev_id: str) -> list[str]:
        """Einheiten hinter einer Geräte-ID: beim aufgeteilten Controller seine Segmente, sonst sie selbst."""
        if dev_id in self.parts:
            return [s for s, _ in self.parts[dev_id]]
        return [dev_id]


def controllers(devices: list[Device]) -> list[Device]:
    return [d for d in devices if d.controller is None]


def build(devices: list[Device], settings: Settings) -> Rig:
    by_id = {d.id: d for d in devices}
    segs: dict[str, list[Device]] = {}
    for d in devices:
        if d.controller is not None and d.controller in by_id:
            segs.setdefault(d.controller, []).append(d)
    units: list[Device] = []
    for d in devices:
        if d.controller is None:
            if d.id not in segs:
                units.append(d)
        elif (c := by_id.get(d.controller)) is not None:
            units.append(effective(d, c, settings))
    return Rig(
        units=units,
        controllers=controllers(devices),
        owner={s.id: cid for cid, ss in segs.items() for s in ss},
        parts={cid: sorted(((s.id, s.start) for s in ss), key=lambda x: x[1]) for cid, ss in segs.items()},
    )


def effective(seg: Device, ctrl: Device, settings: Settings) -> Device:
    """Segment mit den Werten, die es vom Controller erbt."""
    t = device_type(seg, settings)
    cap = seg.max_brightness
    if cap is None:
        cap = t.max_brightness if t is not None and t.max_brightness is not None else device_max_brightness(ctrl, settings)
    gain = seg.color_gain
    if gain is None:
        gain = t.color_gain if t is not None and t.color_gain is not None else device_color_gain(ctrl, settings)
    return seg.model_copy(update={
        "groups": sorted(set(seg.groups) | set(ctrl.groups), key=str.lower),
        "max_brightness": cap,
        "color_gain": tuple(gain),
        "enabled": seg.enabled and ctrl.enabled,
        "psu": ctrl.psu,
    })


def next_id(ctrl_id: str, taken: set[str]) -> str:
    """Nächste freie Segment-ID: <controller>.1, .2 … (höchste vorhandene Nummer + 1)."""
    prefix = ctrl_id + "."
    nums = [int(x[len(prefix):]) for x in taken if x.startswith(prefix) and x[len(prefix):].isdigit()]
    return f"{prefix}{max(nums, default=0) + 1}"


def default_geometry(ctrl: Device, start: int, count: int, settings: Settings) -> Geometry:
    """Lage eines neuen Segments: bei Linien genau das Stück, das es am Controller ist. Sonst wie der Controller."""
    g = ctrl.geometry
    if g.shape != "line":
        return g.model_copy(deep=True)
    n = ctrl.pixel_count
    t = device_type(ctrl, settings)
    length = g.length_m or (t.length_m if t is not None else None) or n / LEDS_PER_M_DEFAULT
    pitch = length / max(n - 1, 1)
    seg_len = max(pitch * (count - 1), 0.01)
    cx = (start + (count - 1) / 2) * pitch - length / 2
    center = rotation_matrix(g.rotation) @ np.array([cx, 0.0, 0.0]) + np.array(g.position)
    r4 = lambda v: round(float(v), 4) + 0.0   # + 0.0 macht aus -0.0 eine 0.0
    update: dict[str, Any] = {"length_m": round(seg_len, 4)}
    m = g.mount
    if m is not None and m.surface in WALLS:
        wstart, along, _, _ = wall_frame(m.surface, settings.room)
        update["mount"] = m.model_copy(update={"along_m": r4(np.dot(center - wstart, along)),
                                               "height_m": r4(center[2])})
    else:
        update["position"] = (r4(center[0]), r4(center[1]), r4(center[2]))
    return g.model_copy(update=update, deep=True)


def from_wled(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Segmente aus WLEDs /json/state: [{name, start, count}]. Leere und 2D-Angaben werden übergangen."""
    out = []
    for i, s in enumerate(state.get("seg") or []):
        if not isinstance(s, dict):
            continue
        start, stop = s.get("start"), s.get("stop")
        if not isinstance(start, int) or not isinstance(stop, int) or stop <= start:
            continue
        name = s.get("n") if isinstance(s.get("n"), str) and s.get("n").strip() else f"Segment {i + 1}"
        out.append({"name": name.strip()[:60], "start": start, "count": stop - start})
    return out
