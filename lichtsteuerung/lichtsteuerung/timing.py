"""Zeitangaben wahlweise in Sekunden, Beats oder Takten (ein Takt = 4 Beats).

Längen in Beats/Takten werden mit dem aktuellen Tempo der Taktuhr in Sekunden umgerechnet.
Ändert sich das Tempo, ändern sich die Längen mit.
"""

from __future__ import annotations

from typing import Literal

TimeUnit = Literal["s", "beats", "bars"]
TIME_UNIT_LABELS = {"s": "Sekunden", "beats": "Beats", "bars": "Takte"}


def to_seconds(value: float, unit: str, bpm: float) -> float:
    if unit == "s" or bpm <= 0:
        return value
    return value * 60.0 / bpm * (4.0 if unit == "bars" else 1.0)
