"""Effekte berechnen: Generatoren, Mischmodi, Ebenenstapel, Modulation und Takt-Sync.

Jeder Generator bekommt die Position der Pixel entlang des Geräts (u = 0..1) und
liefert Farbe (n, 3) plus Deckung (n,), Werte 0..1. Bewegung läuft über eine
Phase, die pro Bild um Tempo × Zeit weiterzählt (oder bei Takt-Sync aus der
Beat-Position kommt). Dadurch springt nichts, wenn man im Editor am Tempo dreht.

Auf mehreren Geräten (render_on, siehe spread.py) kann jedes an einer anderen Stelle im Ablauf sein. Dafür rechnet
render_at eine Ebene so, wie sie um „lag“ früher aussah: Phase und Uhren werden nur für diese Rechnung verschoben.
"""

from __future__ import annotations

import math
import random
from types import SimpleNamespace

import numpy as np

from .model import FLIP_PULSES, SYNC_BARS, Effect, LayerBase
from .modulation import FADERS, ModContext, ParamModulator
from .spread import SEC_CYCLE, SHARED_SEED, Group, Lag, make_lag

F = np.float32


def hex_to_rgb(colors: list[str]) -> np.ndarray:
    return np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in colors], dtype=F) / 255.0


def palette(cols: np.ndarray, p: np.ndarray, wrap: bool) -> np.ndarray:
    """Farbe an Position p (0..1) im Verlauf der Farben cols (k, 3)."""
    k = len(cols)
    if k == 1:
        return np.broadcast_to(cols[0], (len(p), 3)).astype(F)
    if wrap:
        x = (p % 1.0) * k
        i0 = np.floor(x).astype(np.int64) % k
        i1 = (i0 + 1) % k
        f = (x - np.floor(x))[:, None]
    else:
        x = np.clip(p, 0.0, 1.0) * (k - 1)
        i0 = np.minimum(np.floor(x).astype(np.int64), k - 2)
        i1 = i0 + 1
        f = (x - i0)[:, None]
    return (cols[i0] * (1 - f) + cols[i1] * f).astype(F)


def hash01(ix: np.ndarray, iy: np.ndarray, seed: int) -> np.ndarray:
    """Ganzzahlige Koordinaten → Pseudozufall 0..1, reproduzierbar."""
    h = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return (h.astype(np.float64) / 4294967296.0).astype(F)


def value_noise(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = x - x0, y - y0
    sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    ix, iy = x0.astype(np.int64), y0.astype(np.int64)
    a, b = hash01(ix, iy, seed), hash01(ix + 1, iy, seed)
    c, d = hash01(ix, iy + 1, seed), hash01(ix + 1, iy + 1, seed)
    top = a + (b - a) * sx
    bottom = c + (d - c) * sx
    return (top + (bottom - top) * sy).astype(F)


def transform_u(u: np.ndarray, direction: str) -> np.ndarray:
    if direction == "backward":
        return 1.0 - u
    if direction == "center_out":
        return np.abs(2.0 * u - 1.0)
    if direction == "center_in":
        return 1.0 - np.abs(2.0 * u - 1.0)
    return u


def triangle(x):
    """0 → 1 → 0 mit Periode 2."""
    return 1.0 - np.abs((x % 2.0) - 1.0)


class Generator:
    """Basis: aktuelle Parameter (self.p) inkl. Modulation, Phase für Bewegung."""

    stateful = False  # True: Zustand pro Gerät (z. B. Feuer-Simulation)

    def __init__(self, layer: LayerBase, previous: "Generator | None" = None):
        self.layer = layer
        self.p = SimpleNamespace(**{k: getattr(layer, k) for k in type(layer).model_fields})
        self.phase = 0.0
        self.travel = 0.0      # zurückgelegte Strecke (immer vorwärts), für Simulationen in festen Schritten
        # Richtung wechseln bei Schlägen (nur Lauflichter mit flip_on): 1 = eingestellte Richtung, -1 = umgekehrt
        self.flipdir = 1.0
        self.since = math.inf  # Strecke (Phase) seit dem letzten Wechsel: Schweif läuft sauber um
        self.flip_beats = math.inf
        self.flip_back = 0.0   # nach so vielen Beats von selbst zurück (0 = erst beim nächsten Schlag)
        self.flip_armed = True
        self.sync_off = 0.0    # Versatz bei Takt-Sync, damit die Position beim Wechsel nicht springt
        self.rng = random.Random()
        self.mod = ParamModulator(layer, previous.mod if previous else None)
        self.state: dict[object, object] = {}
        if previous is not None:
            self.take_state(previous)
        self.setup()

    def setup(self) -> None:
        pass

    def take_state(self, other: "Generator") -> None:
        self.phase = other.phase
        for k in ("travel", "flipdir", "since", "flip_beats", "flip_back", "flip_armed", "sync_off", "rng"):
            setattr(self, k, getattr(other, k))
        if self.stateful:
            self.state = other.state

    def update(self, dt: float, ctx: ModContext, tempo: float = 1.0) -> None:
        """dt in Echtzeit (für Hüllkurven), tempo = Tempo-Faktor des Effekts (für Bewegung)."""
        for k, v in self.mod.values(dt, ctx).items():
            setattr(self.p, k, v)
        speed = getattr(self.p, "speed", 0.0)
        old = self.phase
        synced = self.layer.sync != "free"
        # Takt-Sync: ein Durchlauf pro Takt-Länge, ausgerichtet am Beat
        base = float(np.sign(speed)) * ctx.beat_pos / (4.0 * SYNC_BARS[self.layer.sync]) if synced else 0.0
        if self._flip_due(dt, ctx):
            if synced:   # an der aktuellen Stelle spiegeln: Tempo bleibt im Takt, die Position springt nicht
                self.sync_off += 2.0 * self.flipdir * base
            self.flipdir = -self.flipdir
            self.since, self.flip_beats, self.flip_back = 0.0, 0.0, 0.0
            p = self.p
            if self.flipdir < 0 and p.flip_max > 0:
                lo = min(max(p.flip_min, 0.25), p.flip_max)
                self.flip_back = lo + self.rng.random() * (p.flip_max - lo)
        if synced:
            self.phase = self.sync_off + self.flipdir * base
        else:
            self.phase += dt * tempo * speed * self.flipdir
        step = abs(self.phase - old)
        self.travel += step
        self.since += step
        self.advance(dt * tempo, ctx)

    @property
    def flipping(self) -> bool:
        return getattr(self.layer, "flip_on", "off") != "off"

    def _flip_due(self, dt: float, ctx: ModContext) -> bool:
        """Soll die Laufrichtung in diesem Bild umdrehen? (Schlag der Quelle, Zufall, Mindestabstand, Rückweg)"""
        if not self.flipping:
            return self.flipdir < 0   # Option abgeschaltet: einmal zurück in die eingestellte Richtung
        p, src = self.p, self.layer.flip_on
        self.flip_beats += dt * ctx.bpm / 60.0
        if src in FLIP_PULSES:
            hit = src in ctx.triggers
        else:   # Pegel: zählt beim Überschreiten der Schwelle, erst wieder nach deutlichem Abfallen
            lvl = ctx.faders[int(src[-1]) - 1] if src in FADERS else ctx.levels.get(src, 0.0)
            thr = max(p.flip_level, 0.02)
            hit = self.flip_armed and lvl >= thr
            if hit:
                self.flip_armed = False
            elif lvl < thr * 0.8:
                self.flip_armed = True
        if hit and self.flip_beats >= p.flip_min and self.rng.random() < p.flip_chance:
            return True
        return self.flipdir < 0 and self.flip_back > 0 and self.flip_beats >= self.flip_back

    def tail_sign(self, legacy: float = 1.0) -> float:
        """Seite des Schweifs (+1 = hinter einem vorwärts laufenden Licht). Ohne Richtungswechsel wie bisher,
        mit ihm immer hinter dem Licht, auch nach dem Umdrehen."""
        if not self.flipping:
            return legacy
        return self.flipdir * (-1.0 if getattr(self.p, "speed", 0.0) < 0 else 1.0)

    def past(self, b: float, s: float) -> float:
        """Phase, an der das Licht die Strecke b zurück war (s = Laufrichtung). Nach einem Wechsel liegt der
        ältere Teil des Wegs gespiegelt: Das Licht läuft über seinen eigenen Schweif zurück."""
        if b <= self.since or not self.flipping:
            return self.phase - s * b
        return self.phase + s * (b - 2.0 * self.since)

    def advance(self, dt: float, ctx: ModContext) -> None:
        pass

    def cycle(self) -> float | None:
        """Phase, nach der sich das Muster wiederholt (für den Versatz zwischen Geräten). None = nicht versetzen,
        weil die Ebene auf jedem Gerät ohnehin zufällig anders aussieht oder stillsteht."""
        return None

    @property
    def moving(self) -> bool:
        return self.layer.speed != 0 or "speed" in self.mod.ranges

    def phase_lag(self, lag: Lag, free: dict[float, float]) -> float:
        """Um so viel Phase liegt ein Gerät mit diesem Versatz zurück. free: Tempo → Phase pro Durchlauf."""
        speed = self.layer.speed
        if self.layer.sync != "free":
            return float(np.sign(self.p.speed)) * lag.beats / (4.0 * SYNC_BARS[self.layer.sync])
        return math.copysign(lag.turns, speed) * free.get(abs(speed), 0.0)

    def lagged(self, lag: Lag, free: dict[float, float]) -> dict[str, object]:
        """Eigene Werte, die für ein Gerät mit diesem Versatz gelten."""
        if self.cycle() is None or not self.moving:
            return {}
        return {"phase": self.phase - self.phase_lag(lag, free)}

    def render_at(self, u: np.ndarray, seed: int, p: SimpleNamespace, lag: Lag | None,
                  free: dict[float, float]) -> tuple[np.ndarray, np.ndarray]:
        """Wie render(), aber mit diesen Parametern und so, wie die Ebene um lag früher aussah."""
        if lag is None and p is self.p:
            return self.render(u, seed)
        new = {"p": p, **(self.lagged(lag, free) if lag is not None else {})}
        keep = {k: getattr(self, k) for k in new}
        self.__dict__.update(new)
        try:
            return self.render(u, seed)
        finally:
            self.__dict__.update(keep)

    def info(self) -> dict | None:
        """Eigene Werte für die Grafiken im Editor (z. B. Formel-Variablen), sonst None."""
        return None

    def render(self, u: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
        raise NotImplementedError


class Gradient(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def cycle(self):
        return 1.0 if self.layer.wrap else 2.0

    def render(self, u, seed):
        p = self.p
        x = u * p.repeat + p.offset - self.phase
        rgb = palette(self.cols, x % 1.0 if p.wrap else triangle(x), p.wrap)
        return rgb, np.ones(len(u), F)


class Wave(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def cycle(self):
        return 1.0

    def render(self, u, seed):
        p = self.p
        s = 0.5 + 0.5 * np.cos(2 * np.pi * (u * p.waves - self.phase))
        thr, half = 1.0 - p.width, p.softness * 0.5
        if half < 1e-3:
            lvl = (s >= thr).astype(F)
        else:
            lo, hi = thr - half, min(1.0, thr + half)
            lvl = np.clip((s - lo) / (hi - lo), 0.0, 1.0)
        alpha = (p.min + (1.0 - p.min) * lvl).astype(F)
        return np.broadcast_to(self.col, (len(u), 3)), alpha


def comet(u: np.ndarray, head: float, length: float, tail: float, sign: float, wrap: bool,
          since: float = math.inf) -> np.ndarray:
    """Helligkeit eines Lichts mit Kopf bei head, Schweif dahinter (gegen die Laufrichtung).

    since: Strecke seit dem letzten Richtungswechsel. Ist sie kürzer als das Licht, liegt der ältere Teil
    des Schweifs gespiegelt auf der anderen Seite (das Licht läuft über seinen Schweif zurück)."""
    n = len(u)
    px = 1.0 / max(n - 1, 1)
    d = ((head - u) * sign) % 1.0 if wrap else (head - u) * sign   # Abstand hinter dem Kopf
    solid = length * (1.0 - tail)

    def profile(b):
        return np.where(b <= solid, 1.0, 1.0 - (b - solid) / max(length - solid, 1e-6))

    lvl = np.where((d >= 0) & (d < min(length, since)), profile(d), 0.0)
    if since < length:
        ds = np.where(d < since, d, d - 1.0) if wrap else d   # vor dem Kopf: negativ
        b = 2.0 * since - ds   # Weg zurück zu dieser Stelle über den Wendepunkt
        lvl = np.maximum(lvl, np.where((b > since) & (b < length), profile(b), 0.0))
    ahead = (1.0 - d) % 1.0 if wrap else -d  # Abstand vor dem Kopf: weiche Vorderkante
    return np.maximum(lvl, np.where((ahead >= 0) & (ahead < px), 1.0 - ahead / px, 0.0)).astype(F)


class Chase(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def cycle(self):
        return 2.0 if self.layer.bounce else 1.0 / self.layer.count

    def render(self, u, seed):
        p = self.p
        alpha = np.zeros(len(u), F)
        count = max(1, int(p.count))
        s = self.tail_sign()
        since = self.since if self.flipping else math.inf
        for j in range(count):
            base = self.phase + j / count
            if p.bounce:
                head = float(triangle(base))
                sign = 1.0 if (base % 2.0) < 1.0 else -1.0
                lvl = comet(u, head, p.length, p.tail, sign * s, False, since)
            else:
                lvl = comet(u, base % 1.0, p.length, p.tail, s, True, since)
            alpha = np.maximum(alpha, lvl)
        return np.broadcast_to(self.col, (len(u), 3)), np.clip(alpha, 0.0, 1.0)


class Noise(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)
        if not hasattr(self, "flow"):
            self.flow = 0.0

    def take_state(self, other):
        super().take_state(other)
        self.flow = getattr(other, "flow", 0.0)

    def advance(self, dt, ctx):
        self.flow += dt * self.p.flow

    def render(self, u, seed):
        p = self.p
        x = (u - self.flow) * p.scale
        y = np.full_like(x, self.phase)
        v = 0.65 * value_noise(x, y, seed) + 0.35 * value_noise(2.0 * x + 13.7, 2.0 * y + 7.3, seed + 1)
        v = np.clip((v - 0.5) * 1.8 + 0.5, 0.0, 1.0) ** p.contrast
        return palette(self.cols, v, False), np.ones(len(u), F)


class Twinkle(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        i = np.arange(n, dtype=np.int64) + seed * 7919
        x = self.phase + hash01(i, np.zeros(n, np.int64), seed)
        k = np.floor(x).astype(np.int64)
        f = x - k
        active = hash01(i, k * 3 + 1, seed) < p.density
        idx = np.minimum((hash01(i, k * 3 + 2, seed) * len(self.cols)).astype(np.int64), len(self.cols) - 1)
        env = (np.sin(np.pi * f) ** p.sharpness) * active
        return self.cols[idx], env.astype(F)


# ---------- Nachbauten beliebter WLED-Effekte ----------
# Die zustandsbehafteten (Feuer, Meteor, Gewitter) simulieren pro Gerät in festen Schritten
# (60 pro Sekunde × Tempo), damit sie unabhängig von der Bildrate gleich aussehen.

SIM_RATE = 60.0
MAX_STEPS = 12


def _steps(gen: "Generator", st: dict) -> int:
    total = int(gen.travel * SIM_RATE)   # Strecke statt Phase: läuft auch nach einem Richtungswechsel vorwärts
    n = max(0, min(MAX_STEPS, total - st.get("done", total - 1)))
    st["done"] = total
    return n


class Fire(Generator):
    """Fire 2012 nach FastLED, Auflösung = Pixelanzahl des Geräts."""

    stateful = True

    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        m = max(n, 3)
        # Mit Pixelzahl: verschieden lange Geräte können sich denselben Zufall teilen (spread same, mirror)
        st = self.state.setdefault((seed, m), {"heat": np.zeros(m, np.float32), "rng": np.random.default_rng(seed)})
        heat, rng = st["heat"], st["rng"]
        for _ in range(_steps(self, st)):
            heat -= rng.random(m).astype(np.float32) * ((p.cooling * 550.0 / m + 2.0) / 255.0)
            np.clip(heat, 0.0, 1.0, out=heat)
            heat[2:] = (heat[1:-1] + 2.0 * heat[:-2]) / 3.0
            if rng.random() < p.sparking:
                y = int(rng.integers(0, min(7, m)))
                heat[y] = min(1.0, heat[y] + rng.uniform(160, 255) / 255.0)
        h = np.interp(u, np.linspace(0.0, 1.0, m), heat).astype(F)
        return palette(self.cols, h, False), np.ones(n, F)


class Candle(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def render(self, u, seed):
        p = self.p
        n = len(u)
        t = self.phase * 3.0
        if p.multi:
            x = np.arange(n, dtype=np.float32) * 7.31
            v = value_noise(x, np.full(n, t, F), seed) * 0.7 + value_noise(x + 3.3, np.full(n, t * 2.7, F), seed + 5) * 0.3
        else:
            x = np.zeros(1, F)
            v0 = value_noise(x, np.full(1, t, F), seed)[0] * 0.7 + value_noise(x, np.full(1, t * 2.7, F), seed + 5)[0] * 0.3
            v = np.full(n, v0, F)
        level = 1.0 - p.intensity * (1.0 - v) * 1.3
        return np.broadcast_to(self.col, (n, 3)), np.clip(level, 0.0, 1.0).astype(F)


class Theater(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def cycle(self):
        return float(self.layer.spacing)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        idx = np.round(u * max(n - 1, 1)).astype(np.int64)
        step = int(np.floor(self.phase))
        lit = ((idx - step) % int(p.spacing)) < min(int(p.width), int(p.spacing) - 1)
        return np.broadcast_to(self.col, (n, 3)), lit.astype(F)


class Meteor(Generator):
    stateful = True

    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def cycle(self):
        return 1.0

    def render(self, u, seed):
        p = self.p
        n = len(u)
        m = max(n, 2)
        st = self.state.setdefault((seed, m), {"trail": np.zeros(m, np.float32), "rng": np.random.default_rng(seed)})
        trail, rng = st["trail"], st["rng"]
        for _ in range(_steps(self, st)):
            fade = rng.random(m) < 0.5  # zufällig ungleichmäßig verglimmen
            trail[fade] *= 1.0 - p.decay
        head = self.phase % 1.0
        pos = np.linspace(0.0, 1.0, m)
        trail[np.abs(pos - head) < p.size / 2] = 1.0
        a = np.interp(u, pos, trail).astype(F)
        return np.broadcast_to(self.col, (n, 3)), a


class Lightning(Generator):
    stateful = True

    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def advance(self, dt, ctx):
        self.clock = getattr(self, "clock", 0.0) + dt

    def take_state(self, other):
        super().take_state(other)
        self.clock = getattr(other, "clock", 0.0)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        now = getattr(self, "clock", 0.0)
        st = self.state.setdefault(seed, {"rng": np.random.default_rng(seed), "flashes": [], "next": now + 0.5})
        rng = st["rng"]
        if now >= st["next"] and p.frequency > 0:
            # Neue Blitzfolge: 1–4 kurze Blitze, dazwischen kurze Pausen
            t = now
            lo, hi = (0.0, 1.0) if p.full else sorted(rng.random(2))
            if hi - lo < 0.15:
                hi = min(1.0, lo + 0.3)
            for k in range(int(rng.integers(1, 5))):
                dur = rng.uniform(0.02, 0.08)
                st["flashes"].append((t, t + dur, lo, hi, 1.0 if k == 0 else rng.uniform(0.3, 0.8)))
                t += dur + rng.uniform(0.04, 0.2)
            st["next"] = t + rng.exponential(1.0 / p.frequency)
        st["flashes"] = [f for f in st["flashes"] if f[1] > now]
        a = np.zeros(n, F)
        for t0, t1, lo, hi, b in st["flashes"]:
            if t0 <= now:
                a = np.maximum(a, np.where((u >= lo) & (u <= hi), b, 0.0).astype(F))
        return np.broadcast_to(self.col, (n, 3)), a


class Strobe(Generator):
    """Blitz bei jedem neuen Durchlauf der Phase. Frei: speed Blitze pro Sekunde, im Takt: round(speed)
    Blitze pro Takt-Länge. Jeder Blitz leuchtet mindestens ein Bild, damit auch sehr kurze nicht
    zwischen zwei Bildern verloren gehen."""

    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)
        self.flash: int | None = getattr(self, "flash", None)   # Nummer des aktuellen Blitzes
        self.started = getattr(self, "started", -1.0)           # Echtzeit des Blitzbeginns
        self.first = getattr(self, "first", False)              # erstes Bild dieses Blitzes
        self.rclock = getattr(self, "rclock", 0.0)
        self.period = getattr(self, "period", 0.1)
        self.before = self.phase                                # Phase im vorigen Bild

    def cycle(self):
        # Blitze im Takt bleiben auf allen Geräten gleichzeitig, sonst zerfällt der Schlag
        return 1.0 if self.layer.sync == "free" else None

    def lagged(self, lag, free):
        new = super().lagged(lag, free)
        if new and self.flash is not None:
            d = self.phase - new["phase"]
            k = int(np.floor(new["phase"]))
            new.update(flash=k, first=k != int(np.floor(self.before - d)),
                       started=self.rclock - (new["phase"] - k) * self.period)
        return new

    def take_state(self, other):
        super().take_state(other)
        for k in ("flash", "started", "first", "rclock", "period"):
            if hasattr(other, k):
                setattr(self, k, getattr(other, k))

    def update(self, dt, ctx, tempo=1.0):
        self.before = self.phase
        super().update(dt, ctx, tempo)
        p = self.p
        self.rclock += dt
        if self.layer.sync != "free":
            n = max(1, round(p.speed))
            bars = SYNC_BARS[self.layer.sync]
            self.phase = ctx.beat_pos / (4.0 * bars) * n
            self.period = 60.0 / max(ctx.bpm, 1.0) * 4.0 * bars / n
        else:
            self.period = 1.0 / max(p.speed * tempo, 1e-6)
        k = int(np.floor(self.phase))
        self.first = k != self.flash
        if self.first:
            self.flash, self.started = k, self.rclock

    def lit(self) -> bool:
        if self.flash is None:
            return False
        return self.first or self.rclock - self.started < min(self.p.duration, 0.5 * self.period)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        rgb = np.broadcast_to(self.cols[self.flash % len(self.cols)] if self.flash is not None else self.cols[0], (n, 3))
        if not self.lit():
            return rgb, np.zeros(n, F)
        count = int(min(20, max(1, round(p.count))))
        width = float(min(1.0, max(0.01, p.width)))
        half = width / 2
        if p.random:
            r = hash01(np.arange(count, dtype=np.int64), np.full(count, self.flash, np.int64), seed)
            centers = half + r * (1.0 - width)
        else:
            centers = (np.arange(count) + 0.5) / count
        core = half * (1.0 - float(min(1.0, max(0.0, p.blur))))
        d = np.abs(u[:, None] - centers[None, :].astype(F))
        if half - core < 1e-6:
            a = (d <= half).astype(F)
        else:
            x = np.clip((half - d) / (half - core), 0.0, 1.0)
            a = (x * x * (3 - 2 * x)).astype(F)   # weich auslaufen
        return rgb, a.max(axis=1)


class Formula(Generator):
    """Farbe und Helligkeit pro Pixel aus zwei Formeln (siehe formula.py). Pro Gerät eigene
    Zufallswerte (rnd, dev). Ein Fehler beim Rechnen macht die Ebene dunkel statt abzustürzen."""

    def setup(self):
        from . import formula as fm
        self.fm = fm
        self.cols = hex_to_rgb(self.layer.colors)
        names = fm.band_names(self.layer.color) | fm.band_names(self.layer.bright)
        self.f_color = fm.Formula(self.layer.color, names)
        self.f_bright = fm.Formula(self.layer.bright, names)
        self.names = names
        self.sec = getattr(self, "sec", 0.0)
        self.kick = getattr(self, "kick", 0.0)
        self.drop = getattr(self, "drop", 0.0)
        self.vars: dict = getattr(self, "vars", {})
        self.beats = getattr(self, "beats", 0.0)
        self.used = fm.used_names(self.layer.color) | fm.used_names(self.layer.bright)
        self.error: str | None = None

    def cycle(self):
        return 1.0 if "t" in self.used else None

    def lagged(self, lag, free):
        beats = self.beats - lag.beats
        v = dict(self.vars, sec=F(self.sec - lag.sec), beat=F(beats % 1.0), bar=F((beats / 4.0) % 1.0))
        if self.moving:
            v["t"] = F(self.phase - self.phase_lag(lag, free))
        return {"vars": v}

    def take_state(self, other):
        super().take_state(other)
        for k in ("sec", "kick", "drop"):
            if hasattr(other, k):
                setattr(self, k, getattr(other, k))

    def advance(self, dt, ctx):
        pass

    def info(self):
        return {"sec": round(self.sec, 4), "kick": round(self.kick, 4), "drop": round(self.drop, 4)}

    def update(self, dt, ctx, tempo=1.0):
        super().update(dt, ctx, tempo)
        self.sec += dt
        trig = ctx.triggers
        self.kick = 1.0 if "beat" in trig else max(0.0, self.kick - dt / 0.25)
        self.drop = 1.0 if "drop" in trig else max(0.0, self.drop - dt / 2.0)
        self.beats = ctx.beat_pos
        p = self.p
        v = {name: F(ctx.levels.get(name, 0.0)) for name in self.names}
        v.update({k: F(val) for k, val in ctx.levels.items() if k.isidentifier()})
        v.update(t=F(self.phase), sec=F(self.sec), beat=F(ctx.beat_pos % 1.0), bar=F((ctx.beat_pos / 4.0) % 1.0),
                 kick=F(self.kick), drop=F(self.drop), buildup=F(ctx.buildup), bpm=F(ctx.bpm),
                 a=F(p.a), b=F(p.b), f1=F(ctx.faders[0]), f2=F(ctx.faders[1]), f3=F(ctx.faders[2]),
                 f4=F(ctx.faders[3]))
        self.vars = v

    def render(self, u, seed):
        n = len(u)
        fm = self.fm
        v = dict(self.vars)
        idx = np.arange(n)
        v.update(x=u.astype(F), i=idx.astype(F), n=F(n), rnd=fm._hash01(idx, seed + 1),
                 dev=fm._hash01(np.zeros(1, np.int64), seed + 7)[0])
        for k in fm.VARIABLES:
            v.setdefault(k, F(0.0))
        try:
            c = self.f_color.eval(v, n)
            a = np.clip(self.f_bright.eval(v, n), 0.0, 1.0)
            self.error = None
        except Exception as e:   # z. B. 1/0 mit festen Zahlen: Ebene dunkel, Hinweis im Editor
            self.error = str(e)
            return np.zeros((n, 3), F), np.zeros(n, F)
        return palette(self.cols, c, True), a.astype(F)


# ---------- Neue Ebenen-Arten (12.12.) ----------
# Plasma, Scanner, Pendel, Polarlicht und Glitch rechnen nur aus der Phase (kein Zustand, Takt-Sync geht).
# Tropfen und Funkenflug leiten jedes Teilchen aus seiner Nummer ab (Zufall per Hash, pro Gerät verschieden),
# brauchen also auch keinen Zustand. Pulsringe merken sich, wann welcher Ring gestartet ist.


def _blob(u: np.ndarray, center: float, size: float) -> np.ndarray:
    """Weicher Lichtpunkt (Gauß) um center mit Halbbreite size."""
    return np.exp(-((u - center) / max(size, 1e-4)) ** 2).astype(F)


class _Clocked(Generator):
    """Eigene Uhr in Sekunden × Tempo-Faktor des Effekts (unabhängig vom speed-Feld der Ebene)."""

    def setup(self):
        if not hasattr(self, "clock"):
            self.clock = 0.0

    def take_state(self, other):
        super().take_state(other)
        self.clock = getattr(other, "clock", 0.0)

    def advance(self, dt, ctx):
        self.clock += dt


class Plasma(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def cycle(self):
        return 1.0

    def render(self, u, seed):
        p = self.p
        t = self.phase * 2 * np.pi
        x = u * p.scale * 2 * np.pi
        off = (seed % 97) * 0.37   # jedes Gerät etwas anders
        v = (np.sin(x + t + off) + np.sin(0.63 * x - 1.3 * t + 1.7 + off)
             + np.sin(1.71 * x + 0.7 * t + 4.1) + np.sin(0.29 * x + 0.4 * t)) / 4.0   # -1..1
        col = palette(self.cols, (v * 0.5 + 0.5) * 1.5 + self.phase * 0.25, True)
        lum = 1.0 - p.contrast * (1.0 - np.abs(np.sin(2.2 * x - 0.9 * t + off)) ** 0.5)
        return col, np.clip(lum, 0.0, 1.0).astype(F)


TRAIL_SAMPLES = 10


class Scanner(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def cycle(self):
        return 1.0 / self.layer.count

    def render(self, u, seed):
        p = self.p
        alpha = np.zeros(len(u), F)
        count = max(1, int(p.count))
        back = 0.12 * p.tail   # Schweif: frühere Positionen, so weit zurück (in Durchgängen)
        s = self.tail_sign(1.0 if p.speed >= 0 else -1.0)
        for j in range(count):
            for k in range(TRAIL_SAMPLES if p.tail > 0 else 1):
                ph = self.past(back * k / TRAIL_SAMPLES, s) + j / count
                head = 0.5 - 0.5 * np.cos(np.pi * triangle(2.0 * ph))   # bremst an den Enden wie KITT
                w = (1.0 - k / TRAIL_SAMPLES) ** 2
                alpha = np.maximum(alpha, _blob(u, head, p.width * 0.6) * w)
        return np.broadcast_to(self.col, (len(u), 3)), np.clip(alpha, 0.0, 1.0)


class Juggle(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def cycle(self):
        return 1.0

    def render(self, u, seed):
        p = self.p
        n = len(u)
        rgb = np.zeros((n, 3), F)
        alpha = np.zeros(n, F)
        count = max(1, int(p.count))
        back = 0.08 * p.tail
        s = self.tail_sign()
        for j in range(count):
            f = 1.0 + j * p.spread * 0.5
            col = self.cols[j % len(self.cols)]
            a = np.zeros(n, F)
            for k in range(TRAIL_SAMPLES if p.tail > 0 else 1):
                ph = self.past(back * k / TRAIL_SAMPLES, s) * f + j * 0.13
                pos = 0.5 + 0.5 * np.sin(2 * np.pi * ph)
                a = np.maximum(a, _blob(u, pos, p.size) * (1.0 - k / TRAIL_SAMPLES) ** 2)
            take = a > alpha
            rgb[take] = col
            alpha = np.maximum(alpha, a)
        return rgb, np.clip(alpha, 0.0, 1.0).astype(F)


class Aurora(_Clocked):
    def setup(self):
        super().setup()
        self.cols = hex_to_rgb(self.layer.colors)
        if not hasattr(self, "flow"):
            self.flow = 0.0

    def take_state(self, other):
        super().take_state(other)
        self.flow = getattr(other, "flow", 0.0)

    def advance(self, dt, ctx):
        super().advance(dt, ctx)
        self.flow += dt * self.p.drift

    def render(self, u, seed):
        p = self.p
        x = (u - self.flow) * p.scale
        y = np.full_like(x, self.phase)
        v = 0.6 * value_noise(x, y, seed) + 0.4 * value_noise(2.3 * x + 5.1, 1.7 * y + 3.3, seed + 3)
        edge = 0.08 + 0.4 * p.softness
        a = np.clip((v - 0.45) / edge + 0.5, 0.0, 1.0) ** 1.5
        c = value_noise(0.5 * x + 11.0, 0.5 * y + 2.0, seed + 7)
        return palette(self.cols, np.clip((c - 0.25) * 2.0, 0.0, 1.0), False), a.astype(F)


class Glitch(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        steps = self.phase * (max(1, round(abs(p.speed))) if self.layer.sync != "free" else 1.0)
        k = int(np.floor(abs(steps)))
        nb = max(2, int(p.blocks))
        # Unregelmäßige Blockgrenzen: jeder Block wird um bis zu „Zerhacken“ verschoben
        x = u * nb + (hash01(np.floor(u * nb).astype(np.int64), np.full(n, k, np.int64), seed) - 0.5) * p.jitter
        b = np.floor(x).astype(np.int64)
        kk = np.full(n, k, np.int64)
        on = hash01(b, kk * 2 + 1, seed) < p.density
        idx = np.minimum((hash01(b, kk * 2 + 2, seed) * len(self.cols)).astype(np.int64), len(self.cols) - 1)
        return self.cols[idx], on.astype(F)


class Drip(_Clocked):
    def setup(self):
        super().setup()
        self.col = hex_to_rgb([self.layer.color])[0]

    def render(self, u, seed):
        p = self.p
        n = len(u)
        fall = 1.0 / max(p.speed, 0.05)              # Sekunden bis zum Ende
        flash = 0.25
        life = fall + flash
        t = self.clock
        i0 = int(np.floor((t - life) * p.rate)) - 1
        i1 = int(np.floor(t * p.rate)) + 1
        alpha = np.zeros(n, F)
        for i in range(max(i0, -1), i1 + 1):
            birth = (i + 0.8 * hash01(np.array([i]), np.array([1]), seed)[0]) / p.rate
            age = t - birth
            if age < 0 or age > life:
                continue
            if age < fall:
                pos = (age / fall) ** 2                 # beschleunigt fallen
                alpha = np.maximum(alpha, _blob(u, pos, p.size))
            else:
                f = 1.0 - (age - fall) / flash
                alpha = np.maximum(alpha, _blob(u, 1.0, p.size * 3) * p.splash * f)
        return np.broadcast_to(self.col, (n, 3)), np.clip(alpha, 0.0, 1.0).astype(F)


class Sparks(_Clocked):
    def setup(self):
        super().setup()
        self.cols = hex_to_rgb(self.layer.colors)

    def render(self, u, seed):
        p = self.p
        n = len(u)
        t = self.clock * p.speed
        life = 2.0                                     # Flugzeit eines Funkens, in Tempo-Zeit
        i0 = int(np.floor((t - life) * p.rate / p.speed)) - 1
        i1 = int(np.floor(t * p.rate / p.speed)) + 1
        idx = np.arange(max(i0, -1), i1 + 1, dtype=np.int64)
        if len(idx) == 0:
            return np.zeros((n, 3), F), np.zeros(n, F)
        z = np.zeros(len(idx), np.int64)
        birth = (idx + hash01(idx, z + 1, seed)) * p.speed / p.rate
        h = p.height * (0.4 + 0.6 * hash01(idx, z + 2, seed))   # Gipfelhöhe des Funkens
        age = (t - birth) / life                                # 0..1
        live = (age >= 0) & (age <= 1)
        if not live.any():
            return np.zeros((n, 3), F), np.zeros(n, F)
        age, h = age[live], h[live]
        pos = 4.0 * h * age * (1.0 - age)                       # Wurfparabel: hoch und zurück
        glow = (1.0 - age) ** 1.5
        d = np.exp(-((u[:, None] - pos[None, :]) / max(p.size, 1e-4)) ** 2) * glow[None, :]
        j = d.argmax(axis=1)
        alpha = d.max(axis=1)
        col = palette(self.cols, age[j], False)
        return col, np.clip(alpha, 0.0, 1.0).astype(F)


class Ripple(_Clocked):
    """Ringe: (Startzeit, Nummer). Gilt für alle Geräte gleich, der Ursprung ist pro Gerät zufällig."""

    def setup(self):
        super().setup()
        self.cols = hex_to_rgb(self.layer.colors)
        if not hasattr(self, "rings"):
            self.rings: list[tuple[float, int]] = []
            self.count = 0
            self.acc = 0.0

    def take_state(self, other):
        super().take_state(other)
        self.rings = list(getattr(other, "rings", []))
        self.count = getattr(other, "count", 0)
        self.acc = getattr(other, "acc", 0.0)

    def _spawn(self):
        self.rings.append((self.clock, self.count))
        self.count += 1

    def advance(self, dt, ctx):
        super().advance(dt, ctx)
        p = self.p
        if p.trigger == "time":
            self.acc += dt * p.rate
            while self.acc >= 1.0:
                self.acc -= 1.0
                self._spawn()
        elif p.trigger in ctx.triggers:
            self._spawn()
        # Regelmäßige Ringe etwas länger merken: ein versetztes Gerät zeigt sie später
        keep, most = (p.life + 1.0 / self.layer.rate, 18) if p.trigger == "time" else (p.life, 16)
        self.rings = [r for r in self.rings if self.clock - r[0] <= keep][-most:]

    def lagged(self, lag, free):
        """Ringe nach der Uhr versetzt (Bruchteil des Abstands), Ringe auf Musik bleiben gleichzeitig."""
        if self.layer.trigger != "time":
            return {}
        return {"clock": self.clock - (lag.turns % 1.0) / self.layer.rate}

    def info(self):
        """Ringe gerade jetzt als [Alter in s, Nummer] (Formbild im Editor rechnet den Ursprung pro Gerät).
        Bei Auslöser Zeit sind bis zu zwei schon verloschene dabei, für versetzte Geräte."""
        return {"r": [[round(self.clock - b, 3), k] for b, k in self.rings]}

    def render(self, u, seed):
        p = self.p
        n = len(u)
        rgb = np.zeros((n, 3), F)
        alpha = np.zeros(n, F)
        for age, k in [(self.clock - b, k) for b, k in self.rings if 0.0 <= self.clock - b <= p.life][-16:]:
            fade = 1.0 - age / p.life
            if p.origin == "center":
                o = 0.5
            elif p.origin == "start":
                o = 0.0
            elif p.origin == "end":
                o = 1.0
            else:
                o = float(hash01(np.array([k]), np.array([5]), seed)[0])
            r = age * p.speed
            a = np.exp(-((np.abs(u - o) - r) / max(p.width, 1e-4)) ** 2) * fade
            take = a > alpha
            rgb[take] = self.cols[k % len(self.cols)]
            alpha = np.maximum(alpha, a.astype(F))
        return rgb, np.clip(alpha, 0.0, 1.0).astype(F)


GENERATORS: dict[str, type[Generator]] = {
    "gradient": Gradient, "wave": Wave, "chase": Chase, "noise": Noise, "twinkle": Twinkle,
    "fire": Fire, "candle": Candle, "theater": Theater, "meteor": Meteor, "lightning": Lightning,
    "strobe": Strobe, "formula": Formula,
    "plasma": Plasma, "scanner": Scanner, "ripple": Ripple, "juggle": Juggle, "aurora": Aurora,
    "drip": Drip, "glitch": Glitch, "sparks": Sparks,
}


class CompiledEffect:
    """Ein Effekt zum Abspielen. Hält Phasen und Hüllkurven über Änderungen hinweg."""

    def __init__(self, effect: Effect, previous: "CompiledEffect | None" = None):
        self.effect = effect
        prev = previous.gens if previous else []
        self.gens: list[Generator] = []
        for i, layer in enumerate(effect.layers):
            cls = GENERATORS[layer.generator]
            old = prev[i] if i < len(prev) and type(prev[i]) is cls else None
            self.gens.append(cls(layer, old))
        self.mod = ParamModulator(effect, previous.mod if previous else None)
        self.brightness = effect.brightness
        self.speed = effect.speed
        self.places = 1   # wie viele Geräte (eines Typs) der Effekt höchstens hatte, für spread = offset
        # Eigene Modulationen je Gerät, nur für Ebenen mit LFO oder Zufall: Gerät → je Ebene (zuletzt der Effekt)
        self._place_mods: dict[int, list[ParamModulator | None]] = {}
        self._place_vals: dict[int, list[dict]] = {}
        self._plan_offset()

    def _plan_offset(self) -> None:
        """Wie lang ein Durchlauf ist (Lag in spread.py): je Tempo in Phase, insgesamt in Sekunden und Beats."""
        free: dict[float, float] = {}
        beats = 0.0
        for g in self.gens:
            cycle = g.cycle()
            if isinstance(g, Formula) and "bar" in g.used:
                beats = max(beats, 4.0)
            if cycle is None or not g.moving:
                continue
            if g.layer.sync != "free":
                beats = max(beats, cycle * 4.0 * SYNC_BARS[g.layer.sync])
            else:
                v = abs(g.layer.speed)
                free[v] = max(free.get(v, 0.0), cycle)
        for holder in (self.effect, *self.effect.layers):
            for m in holder.mods:
                if m.source == "lfo" and m.sync != "free":
                    beats = max(beats, 4.0 * SYNC_BARS[m.sync])
        self._free, self._beats = free, beats
        tempo = self.effect.speed
        self._sec = max((c / (v * tempo) for v, c in free.items() if v * tempo > 0), default=SEC_CYCLE)

    def lag(self, place: int) -> Lag | None:
        if place <= 0 or self.effect.spread != "offset":
            return None
        return make_lag(place, self.effect.offset, self._sec, self._beats)

    def advance(self, dt: float, ctx: ModContext | None = None) -> None:
        ctx = ctx or ModContext()
        vals = self.mod.values(dt, ctx)
        self.brightness = vals.get("brightness", self.effect.brightness)
        self.speed = vals.get("speed", self.effect.speed)
        for g in self.gens:
            g.update(dt, ctx, self.speed)
        self._advance_places(dt, ctx)

    def _advance_places(self, dt: float, ctx: ModContext) -> None:
        """LFO und Zufall laufen auf versetzten Geräten ebenfalls versetzt. Alle anderen Quellen nicht."""
        mods = [g.mod for g in self.gens] + [self.mod]
        if self.effect.spread != "offset" or not any(m.periodic for m in mods):
            self._place_mods, self._place_vals = {}, {}
            return
        for k in range(1, self.places):
            own = self._place_mods.get(k)
            if own is None:
                own = self._place_mods[k] = [m.twin(k) if m.periodic else None for m in mods]
            lag = self.lag(k)
            self._place_vals[k] = [m.values(dt, ctx, lag) if m is not None else {} for m in own]

    def info(self) -> dict:
        """Werte gerade jetzt für die Grafiken im Editor: je Ebene die modulierten Parameter („p“),
        je Modulation [Quelle, Ergebnis] („m“), die Phase („ph“) und eigene Werte („v“); dazu der ganze Effekt."""
        def mods(pm: ParamModulator) -> list[list[float]]:
            return [[round(st.src, 4), round(st.out, 4)] for st in pm.states]

        layers = []
        for g in self.gens:
            d = {"p": {k: round(float(getattr(g.p, k)), 4) for k in g.mod.ranges}, "m": mods(g.mod),
                 "ph": round(float(g.phase), 5)}
            if g.flipping:
                d["fd"] = g.flipdir   # Laufrichtung (Richtung wechseln bei), für den Schweif im Formbild
            extra = g.info()
            if extra:
                d["v"] = extra
            layers.append(d)
        return {"fx": {"brightness": round(float(self.brightness), 4), "speed": round(float(self.speed), 4),
                       "m": mods(self.mod)}, "layers": layers}

    def layer_strips(self, u: np.ndarray, seed: int = 0) -> list[np.ndarray]:
        """Was jede Ebene für sich beiträgt (Mini-Vorschau im Editor), als hätte sie Schwarz unter sich.

        Auch stumme Ebenen werden gezeigt, damit man sieht, was sie täten. Maskieren zeigt die Maske weiß."""
        out: list[np.ndarray] = []
        for g in self.gens:
            p = g.p
            try:
                rgb, a = g.render(transform_u(u, p.direction), seed)
            except Exception:
                out.append(np.zeros((len(u), 3), F))
                continue
            a = np.asarray(a, F) * p.opacity
            if p.blend == "mask":
                m = (rgb.max(axis=1) * a)[:, None]
                c = np.repeat(m, 3, axis=1)
            else:
                c = rgb * a[:, None]
            out.append(np.clip(c * self.brightness, 0.0, 1.0).astype(F))
        return out

    def render_on(self, group: Group, inspect: int | None = None) -> tuple[list[np.ndarray], list | None]:
        """Bilder für alle Geräte der Gruppe, dazu die Ebenen von Gerät Nr. inspect (siehe render, capture).
        Baugleiche Geräte können sich ein Bild teilen: vor dem Ändern kopieren."""
        mode = self.effect.spread
        # Ausgeschaltete Geräte kommen einzeln dran: das darf die Zahl der versetzten nicht wieder verkleinern
        self.places = max(self.places, group.places)
        cap: list | None = None if inspect is None else []
        if mode == "long":
            whole = self.render(group.chain, SHARED_SEED, cap)
            if cap is not None:
                cap = [(group.cut(rgb, inspect), group.cut(a, inspect), *rest) for rgb, a, *rest in cap]
            return [group.cut(whole, i) for i in range(len(group.slots))], cap
        frames: list[np.ndarray] = []
        done: dict[int, np.ndarray] = {}
        for i, s in enumerate(group.slots):
            c = cap if i == inspect else None
            if mode not in ("same", "mirror"):
                frames.append(self.render(s.u, s.seed, c, group.rank[i]))
                continue
            flip = mode == "mirror" and group.rank[i] % 2 == 1
            if flip and not group.even[i]:
                frames.append(self.render(1.0 - s.u, SHARED_SEED, c))
                continue
            k = group.twin[i]
            if k not in done or c is not None:
                done[k] = self.render(s.u, SHARED_SEED, c)
            if flip and c is not None:
                cap = [(rgb[::-1], a[::-1], *rest) for rgb, a, *rest in c]
            frames.append(done[k][::-1] if flip else done[k])
        return frames, cap

    def where(self, group: Group, i: int) -> dict:
        """Was Gerät i vom Effekt zeigt, für die Grafiken im Editor: Stelle im Effekt = a + b × Stelle auf dem
        Gerät, Pixelzahl n, Zufall seed, Versatz je Ebene (ph Phase, clk Uhr der Pulsringe), in Sekunden und Beats."""
        s, mode, a, b, n, seed = group.slots[i], self.effect.spread, 0.0, 1.0, len(group.slots[i].u), group.slots[i].seed
        if mode in ("same", "mirror", "long"):
            seed = SHARED_SEED
        if mode == "mirror" and group.rank[i] % 2 == 1:
            a, b = 1.0, -1.0
        elif mode == "long":
            part = group.cut(group.chain, i)
            a, b, n = float(part[0]), float(part[-1] - part[0]), len(group.chain)
        lag = self.lag(group.rank[i])
        out = {"seed": seed, "n": n, "a": round(a, 5), "b": round(b, 5)}
        if lag is not None:
            ph, clk = [], []
            for g in self.gens:
                new = g.lagged(lag, self._free)
                ph.append(round(float(self._lag_of(g, lag)), 5))
                clk.append(round(float(g.clock - new["clock"]), 4) if "clock" in new else 0.0)
            out.update(sec=round(lag.sec, 4), beats=round(lag.beats, 4), ph=ph, clk=clk)
        return out

    def _lag_of(self, g: Generator, lag: Lag) -> float:
        return g.phase_lag(lag, self._free) if g.cycle() is not None and g.moving else 0.0

    def render(self, u: np.ndarray, seed: int = 0, capture: list | None = None, place: int = 0) -> np.ndarray:
        """place: das wievielte Gerät (nur bei spread = offset, 0 = ohne Versatz).

        capture: Liste, in die je Ebene (rgb, Deckung, Deckkraft, Mischen, aktiv) kommt (Ebenen-Streifen und
        Pixel-Lupe im Editor). Dann werden auch stumme Ebenen gerechnet, damit man sieht, was sie täten."""
        n = len(u)
        out = np.zeros((n, 3), F)
        lag = self.lag(place)
        own = self._place_vals.get(place) if lag is not None else None
        for i, g in enumerate(self.gens):
            p = SimpleNamespace(**{**vars(g.p), **own[i]}) if own and own[i] else g.p
            on = p.enabled and p.opacity > 0
            if not on and capture is None:
                continue
            if on:
                rgb, a = g.render_at(transform_u(u, p.direction), seed, p, lag, self._free)
            else:
                try:
                    rgb, a = g.render_at(transform_u(u, p.direction), seed, p, lag, self._free)
                except Exception:
                    rgb, a = np.zeros((n, 3), F), np.zeros(n, F)
            if capture is not None:
                capture.append((rgb, np.broadcast_to(np.asarray(a, F), (n,)), float(p.opacity), p.blend, bool(p.enabled)))
            if not on:
                continue
            if p.blend == "normal":
                a = (a * p.opacity)[:, None]
                out = out * (1 - a) + rgb * a
            elif p.blend == "add":
                out = out + rgb * (a * p.opacity)[:, None]
            elif p.blend == "multiply":
                out = out * (1 - (a * p.opacity)[:, None] * (1 - rgb))
            elif p.blend == "mask":
                m = (rgb.max(axis=1) * a)[:, None]
                out = out * (1 - p.opacity * (1 - m))
        brightness = own[-1].get("brightness", self.brightness) if own else self.brightness
        return np.clip(out * brightness, 0.0, 1.0).astype(F)
