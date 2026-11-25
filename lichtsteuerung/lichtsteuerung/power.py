"""Strombegrenzung als letzter Schritt vor dem Senden.

Schätzung pro Bild: Ruhestrom + Summe aller Kanalwerte × mA pro Kanal.
Bei Überschreitung wird die Helligkeit proportional gesenkt (nicht abgeschnitten),
Farben und Verläufe bleiben dadurch erhalten.

Reihenfolge:
1. Grenze pro Gerät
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
                 settings: Settings) -> PowerReport:
    """Begrenzt die Bilder in-place. frames: Geräte-ID → float-Array (n, 3), Werte 0..1."""
    p = settings.power
    rep = PowerReport()
    idle_ma: dict[str, float] = {}
    color_ma: dict[str, float] = {}

    for d in devices:
        f = frames.get(d.id)
        if f is None:
            continue
        idle, color = estimate_ma(f, p.ma_per_channel, p.idle_ma_per_led)
        rep.device_raw_ma[d.id] = idle + color
        limit_ma = device_limit_a(d, settings) * 1000.0
        factor = 1.0
        if idle + color > limit_ma and color > 0:
            factor = max(0.0, (limit_ma - idle) / color)
        idle_ma[d.id] = idle
        color_ma[d.id] = color * factor
        rep.device_factor[d.id] = factor

    psu_by_id = {x.id: x for x in psus}
    groups: dict[str, list[str]] = {}
    for d in devices:
        if d.id in color_ma and d.psu in psu_by_id:
            groups.setdefault(d.psu, []).append(d.id)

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
    return rep
