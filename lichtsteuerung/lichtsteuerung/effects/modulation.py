"""Modulation: Quellen (Audio, Beat, LFO, Zufall, Fader) mit Hüllkurve auf Parameter anwenden."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from ..timing import to_seconds
from .model import SYNC_BARS, Modulation
from .spread import Lag

LEVEL_SOURCES = ("bass", "mid", "high", "volume")   # Standard ohne Audio; Bänder sind frei einstellbar
TRIGGER_SOURCES = ("beat", "bar", "drop", "kick_hit", "snare_hit", "hihat_on", "vocal_on")
FADERS = ("fader1", "fader2", "fader3", "fader4")
# Abschnitts-Quellen: 1, solange die Audio-Erkennung in diesem Abschnitt ist, sonst 0
SECTION_SOURCES = ("sec_drop", "sec_buildup", "sec_breakdown", "sec_quiet", "sec_normal", "sec_silence")


@dataclass
class ModContext:
    """Zustand von Audio und Takt für ein Bild. Ohne Audio: alles 0, Takt läuft mit Standard-BPM."""

    levels: dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in LEVEL_SOURCES})
    triggers: frozenset[str] = frozenset()
    buildup: float = 0.0
    beat_pos: float = 0.0   # fortlaufende Beat-Zählung, ganzzahlig = Schlag, Vielfache von 4 = Taktanfang
    bpm: float = 120.0
    faders: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    section: str = ""   # aktueller Abschnitt der Audio-Erkennung ("" = unbekannt, z. B. ohne Audio)


def field_range(model: type[BaseModel], name: str) -> tuple[float, float]:
    lo, hi = -math.inf, math.inf
    for m in model.model_fields[name].metadata:
        for attr in ("ge", "gt"):
            if getattr(m, attr, None) is not None:
                lo = getattr(m, attr)
        for attr in ("le", "lt"):
            if getattr(m, attr, None) is not None:
                hi = getattr(m, attr)
    return lo, hi


def _hash01(k: int, salt: int) -> float:
    h = (k * 2654435761 + salt * 40503 + 12345) & 0xFFFFFFFF
    h = ((h ^ (h >> 15)) * 2246822519) & 0xFFFFFFFF
    return (h ^ (h >> 13)) / 4294967296.0


def _lfo(shape: str, x: float) -> float:
    x %= 1.0
    if shape == "triangle":
        return 1.0 - abs(1.0 - 2.0 * x)
    if shape == "saw":
        return x
    if shape == "square":
        return 1.0 if x < 0.5 else 0.0
    return 0.5 - 0.5 * math.cos(2 * math.pi * x)


class ModState:
    """Laufzeit-Zustand einer Modulation (Hüllkurve, LFO-Phase)."""

    _salt = 0

    def __init__(self, mod: Modulation):
        self.mod = mod
        self.env = 0.0
        self.phase = 0.0
        self.trig_t: float | None = None  # Zeit seit letztem Impuls
        self.trig_from = 0.0
        self.src = 0.0   # Quelle gerade jetzt (Impuls: 1 im Bild des Auslösers), für die Grafik im Editor
        self.out = 0.0   # was beim Parameter ankommt (0..1, vor der Stärke)
        ModState._salt += 1
        self.salt = ModState._salt

    def _periodic(self, dt: float, ctx: ModContext, lag: Lag | None = None) -> float:
        m = self.mod
        if m.sync != "free":
            x = (ctx.beat_pos - (lag.beats if lag else 0.0)) / (4.0 * SYNC_BARS[m.sync])
        else:
            self.phase += dt * m.rate
            x = self.phase - (lag.turns if lag else 0.0)
        if m.source == "lfo":
            return _lfo(m.shape, x)
        k = math.floor(x)
        f = x - k
        a, b = _hash01(k, self.salt), _hash01(k + 1, self.salt)
        w = 0.5 - 0.5 * math.cos(math.pi * f)
        return a + (b - a) * w

    def step(self, dt: float, ctx: ModContext, lag: Lag | None = None) -> float:
        """lag: Versatz eines Geräts (spread.py), wirkt nur auf LFO und Zufall."""
        m = self.mod
        # Anstieg/Abklingen wahlweise in Beats oder Takten: mit dem aktuellen Tempo in Sekunden
        attack_s = to_seconds(m.attack, m.attack_unit, ctx.bpm)
        release_s = to_seconds(m.release, m.release_unit, ctx.bpm)
        if m.source in TRIGGER_SOURCES:
            self.src = 1.0 if m.source in ctx.triggers else 0.0
            if m.source in ctx.triggers:
                self.trig_t, self.trig_from = 0.0, self.env
            elif self.trig_t is not None:
                self.trig_t += dt
            t = self.trig_t
            attack = attack_s if attack_s > dt else 0.0  # kürzer als ein Bild = sofort
            if t is None:
                self.env = 0.0
            elif attack > 0 and t < attack:
                self.env = self.trig_from + (1.0 - self.trig_from) * (t + dt) / attack
            else:
                rest = max(0.0, t - attack)
                self.env = 0.0 if release_s <= 0 and rest > 0 else math.exp(-3.0 * rest / max(release_s, 1e-6))
                if self.env < 1e-3:
                    self.env, self.trig_t = 0.0, None
            self.out = 1.0 - self.env if m.invert else self.env
            return self.out

        if m.source in SECTION_SOURCES:
            target = 1.0 if ctx.section == m.source[4:] else 0.0
        elif m.source == "buildup":
            target = ctx.buildup
        elif m.source in FADERS:
            target = ctx.faders[int(m.source[-1]) - 1]
        elif m.source in ("lfo", "random"):
            target = self._periodic(dt, ctx, lag)
        else:  # Pegel eines Bands oder Gesamtpegel; Band, das es nicht gibt: 0
            target = ctx.levels.get(m.source, 0.0)
        if m.invert:
            target = 1.0 - target
        self.src = target
        # Hüllkurve: Zeitkonstante = Anstieg bzw. Abklingen / 3 (nach der Zeit ca. 95 % erreicht)
        tau = (attack_s if target > self.env else release_s) / 3.0
        coef = 1.0 if tau <= 0 else 1.0 - math.exp(-dt / tau)
        self.env += (target - self.env) * coef
        self.out = self.env
        return self.env


class ParamModulator:
    """Wendet alle Modulationen eines Objekts (Ebene oder Effekt) auf seine Zahlen-Parameter an."""

    def __init__(self, obj: BaseModel, previous: "ParamModulator | None" = None):
        self.obj = obj
        self.states = [ModState(m) for m in obj.mods]
        if previous is not None:  # Hüllkurven beim Bearbeiten nicht zurücksetzen
            for i, st in enumerate(self.states):
                if i < len(previous.states) and previous.states[i].mod.source == st.mod.source:
                    st.env, st.phase = previous.states[i].env, previous.states[i].phase
                    st.trig_t, st.salt = previous.states[i].trig_t, previous.states[i].salt
        self.ranges = {m.param: field_range(type(obj), m.param) for m in obj.mods}
        self.periodic = any(m.source in ("lfo", "random") for m in obj.mods)

    def twin(self, place: int) -> "ParamModulator":
        """Eigene Hüllkurven für ein versetztes Gerät, ab dem jetzigen Stand. Zufall läuft dort anders."""
        t = ParamModulator(self.obj, self)
        for st in t.states:
            if st.mod.source == "random":
                st.salt += 7919 * place
        return t

    def values(self, dt: float, ctx: ModContext, lag: Lag | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for st in self.states:
            v = st.step(dt, ctx, lag)
            p = st.mod.param
            lo, hi = self.ranges[p]
            base = out.get(p, getattr(self.obj, p))
            span = (hi - lo) if math.isfinite(hi - lo) else 1.0
            val = min(hi, max(lo, base + st.mod.amount * v * span))
            out[p] = round(val) if isinstance(getattr(self.obj, p), int) else val
        return out
