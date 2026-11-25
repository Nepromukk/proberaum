"""Testeffekte für Phase 1: Verkabelung, Pixelreihenfolge und Strombegrenzung prüfen.

Ab Phase 2 kommt die Effekt-Engine mit Ebenen dazu. Sie nutzt dieselbe Schnittstelle
(render(t, n) → Array (n, 3) mit Werten 0..1), die Render-Schleife bleibt unverändert.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np


@dataclass(frozen=True)
class Param:
    name: str
    label: str
    kind: Literal["color", "float", "int"]
    default: Any
    min: float | None = None
    max: float | None = None
    step: float | None = None


def parse_color(value: Any) -> np.ndarray:
    """'#ff8800' → array([1.0, 0.53, 0.0])"""
    if isinstance(value, str):
        s = value.strip().lstrip("#")
        if len(s) == 6:
            try:
                return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0
            except ValueError:
                pass
    raise ValueError(f"Ungültige Farbe: {value!r} (erwartet #rrggbb)")


def hue_to_rgb(h: np.ndarray) -> np.ndarray:
    """Farbton 0..1 → volle Sättigung und Helligkeit, Ergebnis (n, 3)."""
    h6 = (h % 1.0) * 6.0
    i = np.floor(h6).astype(np.int64) % 6
    f = (h6 - np.floor(h6)).astype(np.float32)
    one = np.ones_like(f)
    zero = np.zeros_like(f)
    q, t = 1.0 - f, f
    r = np.choose(i, [one, q, zero, zero, t, one])
    g = np.choose(i, [t, one, one, q, zero, zero])
    b = np.choose(i, [zero, zero, t, one, one, q])
    return np.stack([r, g, b], axis=1).astype(np.float32)


class TestEffect:
    id: str = ""
    label: str = ""
    params: tuple[Param, ...] = ()

    def __init__(self, values: dict[str, Any] | None = None):
        self.values = self.validate(values or {})

    @classmethod
    def validate(cls, values: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for p in cls.params:
            v = values.get(p.name, p.default)
            if p.kind == "color":
                parse_color(v)
            else:
                try:
                    v = float(v) if p.kind == "float" else int(round(float(v)))
                except (TypeError, ValueError):
                    raise ValueError(f"{p.label}: Zahl erwartet, bekommen {v!r}") from None
                if p.min is not None:
                    v = max(p.min, v)
                if p.max is not None:
                    v = min(p.max, v)
            out[p.name] = v
        return out

    def render(self, t: float, n: int) -> np.ndarray:
        raise NotImplementedError


_BRIGHTNESS = Param("brightness", "Helligkeit", "float", 0.5, 0.0, 1.0, 0.01)


class Off(TestEffect):
    id, label = "off", "Aus (schwarz)"

    def render(self, t, n):
        return np.zeros((n, 3), dtype=np.float32)


class Solid(TestEffect):
    id, label = "solid", "Einfarbig"
    params = (Param("color", "Farbe", "color", "#ffffff"), _BRIGHTNESS)

    def render(self, t, n):
        c = parse_color(self.values["color"]) * self.values["brightness"]
        return np.broadcast_to(c, (n, 3)).astype(np.float32)


class Rainbow(TestEffect):
    id, label = "rainbow", "Regenbogen"
    params = (
        Param("speed", "Tempo (Umläufe/s)", "float", 0.2, -3.0, 3.0, 0.05),
        Param("scale", "Farbkreise pro Gerät", "float", 1.0, 0.1, 10.0, 0.1),
        _BRIGHTNESS,
    )

    def render(self, t, n):
        h = np.arange(n, dtype=np.float32) / max(n, 1) * self.values["scale"] + t * self.values["speed"]
        return hue_to_rgb(h) * self.values["brightness"]


class Chase(TestEffect):
    id, label = "chase", "Lauflicht"
    params = (
        Param("color", "Farbe", "color", "#ff2000"),
        Param("speed", "Tempo (Pixel/s)", "float", 40.0, -300.0, 300.0, 1.0),
        Param("width", "Breite (Pixel)", "int", 12, 1, 200, 1),
        Param("brightness", "Helligkeit", "float", 1.0, 0.0, 1.0, 0.01),
    )

    def render(self, t, n):
        head = (t * self.values["speed"]) % n
        idx = np.arange(n, dtype=np.float32)
        # Abstand hinter dem Kopf (mit Umlauf), weich auslaufender Schweif
        dist = (head - idx) % n
        w = self.values["width"]
        level = np.clip(1.0 - dist / w, 0.0, 1.0) ** 2
        c = parse_color(self.values["color"]) * self.values["brightness"]
        return (level[:, None] * c[None, :]).astype(np.float32)


class Gradient(TestEffect):
    id, label = "gradient", "Verlauf (Anfang → Ende)"
    params = (
        Param("color_a", "Farbe Anfang", "color", "#ff0000"),
        Param("color_b", "Farbe Ende", "color", "#0000ff"),
        _BRIGHTNESS,
    )

    def render(self, t, n):
        a = parse_color(self.values["color_a"])
        b = parse_color(self.values["color_b"])
        x = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
        return ((1 - x) * a + x * b) * self.values["brightness"]


EFFECTS: dict[str, type[TestEffect]] = {e.id: e for e in (Off, Solid, Rainbow, Chase, Gradient)}


def create(effect_id: str, values: dict[str, Any] | None = None) -> TestEffect:
    cls = EFFECTS.get(effect_id)
    if cls is None:
        raise ValueError(f"Unbekannter Effekt: {effect_id}")
    return cls(values)


def catalog() -> list[dict[str, Any]]:
    return [{"id": e.id, "label": e.label, "params": [asdict(p) for p in e.params]}
            for e in EFFECTS.values()]
