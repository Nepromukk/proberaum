"""Strombegrenzung als letzter Schritt vor dem Senden.

Schätzung pro Bild: Ruhestrom + Summe aller Kanalwerte × mA pro Kanal.
Bei Überschreitung wird die Helligkeit proportional gesenkt (nicht abgeschnitten),
Farben und Verläufe bleiben dadurch erhalten.

Reihenfolge:
1. Grenze pro Gerät (Segmente eines Controllers teilen sich seine Grenze)
2. Grenze pro Netzteil-Gruppe: alle Geräte am selben Netzteil teilen sich das Budget
   und werden mit demselben Faktor gedimmt
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .models import Device, Psu, Settings, device_limit_a


@dataclass
class PowerReport:
    device_ma: dict[str, float] = field(default_factory=dict)      # nach Begrenzung
    device_raw_ma: dict[str, float] = field(default_factory=dict)  # vorher
    device_factor: dict[str, float] = field(default_factory=dict)  # 1.0 = nicht begrenzt
    psu_ma: dict[str, float] = field(default_factory=dict)
    psu_factor: dict[str, float] = field(default_factory=dict)


def estimate_ma(frame: np.ndarray, ma_per_channel: float, idle_ma_per_led: float) -> tuple[float, float]:
    """(Ruhestrom, Farbstrom) in mA für ein Bild mit Werten 0..1."""
    idle = frame.shape[0] * idle_ma_per_led
    color = float(frame.sum()) * ma_per_channel
    return idle, color


def apply_limits(frames: dict[str, np.ndarray], devices: list[Device], psus: list[Psu],
                 settings: Settings, owner: dict[str, str] | None = None) -> PowerReport:
    """Begrenzt die Bilder in-place. frames: Geräte-/Segment-ID → float-Array (n, 3), Werte 0..1.

    owner: Segment-ID → Controller-ID. Segmente eines Controllers teilen sich dessen Stromgrenze und
    Netzteil. Für aufgeteilte Controller steht die Summe zusätzlich unter ihrer eigenen ID im Bericht."""
    p = settings.power
    owner = owner or {}
    by_id = {d.id: d for d in devices}
    rep = PowerReport()
    idle_ma: dict[str, float] = {}
    color_ma: dict[str, float] = {}
    members: dict[str, list[str]] = {}
    for uid in frames:
        members.setdefault(owner.get(uid, uid), []).append(uid)

    for cid, ids in members.items():
        ctrl = by_id.get(cid)
        if ctrl is None:
            continue
        for uid in ids:
            idle_ma[uid], color_ma[uid] = estimate_ma(frames[uid], p.ma_per_channel, p.idle_ma_per_led)
            rep.device_raw_ma[uid] = idle_ma[uid] + color_ma[uid]
        idle = sum(idle_ma[u] for u in ids)
        color = sum(color_ma[u] for u in ids)
        limit_ma = device_limit_a(ctrl, settings) * 1000.0
        factor = 1.0
        if idle + color > limit_ma and color > 0:
            factor = max(0.0, (limit_ma - idle) / color)
        for uid in ids:
            color_ma[uid] *= factor
            rep.device_factor[uid] = factor

    psu_by_id = {x.id: x for x in psus}
    groups: dict[str, list[str]] = {}
    for cid, ids in members.items():
        ctrl = by_id.get(cid)
        if ctrl is not None and ctrl.psu in psu_by_id:
            groups.setdefault(ctrl.psu, []).extend(u for u in ids if u in color_ma)

    for psu_id, ids in groups.items():
        budget_ma = psu_by_id[psu_id].budget_a * 1000.0
        idle_sum = sum(idle_ma[i] for i in ids)
        color_sum = sum(color_ma[i] for i in ids)
        g = 1.0
        if idle_sum + color_sum > budget_ma and color_sum > 0:
            g = max(0.0, (budget_ma - idle_sum) / color_sum)
            for i in ids:
                color_ma[i] *= g
                rep.device_factor[i] *= g
        rep.psu_factor[psu_id] = g
        rep.psu_ma[psu_id] = idle_sum + sum(color_ma[i] for i in ids)

    for dev_id, factor in rep.device_factor.items():
        if factor < 1.0:
            frames[dev_id] *= factor
        rep.device_ma[dev_id] = idle_ma[dev_id] + color_ma[dev_id]

    # Aufgeteilte Controller: Summe ihrer Segmente, für Anzeige und Warnung
    for cid, ids in members.items():
        if cid in frames or cid not in by_id:
            continue
        rep.device_raw_ma[cid] = sum(rep.device_raw_ma[u] for u in ids)
        rep.device_ma[cid] = sum(rep.device_ma[u] for u in ids)
        rep.device_factor[cid] = min(rep.device_factor[u] for u in ids)
    return rep
