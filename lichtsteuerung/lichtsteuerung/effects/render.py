"""Effekte berechnen: Generatoren, Mischmodi, Ebenenstapel, Modulation und Takt-Sync.

Jeder Generator bekommt die Position der Pixel entlang des Geräts (u = 0..1) und
liefert Farbe (n, 3) plus Deckung (n,), Werte 0..1. Bewegung läuft über eine
Phase, die pro Bild um Tempo × Zeit weiterzählt (oder bei Takt-Sync aus der
Beat-Position kommt). Dadurch springt nichts, wenn man im Editor am Tempo dreht.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from .model import SYNC_BARS, Effect, LayerBase
from .modulation import ModContext, ParamModulator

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
        self.mod = ParamModulator(layer, previous.mod if previous else None)
        self.state: dict[int, object] = {}
        if previous is not None:
            self.take_state(previous)
        self.setup()

    def setup(self) -> None:
        pass

    def take_state(self, other: "Generator") -> None:
        self.phase = other.phase
        if self.stateful:
            self.state = other.state

    def update(self, dt: float, ctx: ModContext, tempo: float = 1.0) -> None:
        """dt in Echtzeit (für Hüllkurven), tempo = Tempo-Faktor des Effekts (für Bewegung)."""
        for k, v in self.mod.values(dt, ctx).items():
            setattr(self.p, k, v)
        speed = getattr(self.p, "speed", 0.0)
        if self.layer.sync != "free":
            # Ein Durchlauf pro Takt-Länge, ausgerichtet am Beat
            self.phase = float(np.sign(speed)) * ctx.beat_pos / (4.0 * SYNC_BARS[self.layer.sync])
        else:
            self.phase += dt * tempo * speed
        self.advance(dt * tempo, ctx)

    def advance(self, dt: float, ctx: ModContext) -> None:
        pass

    def render(self, u: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
        raise NotImplementedError


class Gradient(Generator):
    def setup(self):
        self.cols = hex_to_rgb(self.layer.colors)

    def render(self, u, seed):
        p = self.p
        x = u * p.repeat + p.offset - self.phase
        rgb = palette(self.cols, x % 1.0 if p.wrap else triangle(x), p.wrap)
        return rgb, np.ones(len(u), F)


class Wave(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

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


def comet(u: np.ndarray, head: float, length: float, tail: float, sign: float, wrap: bool) -> np.ndarray:
    """Helligkeit eines Lichts mit Kopf bei head, Schweif dahinter (gegen die Laufrichtung)."""
    n = len(u)
    px = 1.0 / max(n - 1, 1)
    d = ((head - u) * sign) % 1.0 if wrap else (head - u) * sign   # Abstand hinter dem Kopf
    solid = length * (1.0 - tail)
    behind = np.where(d <= solid, 1.0, 1.0 - (d - solid) / max(length - solid, 1e-6))
    lvl = np.where((d >= 0) & (d < length), behind, 0.0)
    ahead = (1.0 - d) % 1.0 if wrap else -d  # Abstand vor dem Kopf: weiche Vorderkante
    return np.maximum(lvl, np.where((ahead >= 0) & (ahead < px), 1.0 - ahead / px, 0.0)).astype(F)


class Chase(Generator):
    def setup(self):
        self.col = hex_to_rgb([self.layer.color])[0]

    def render(self, u, seed):
        p = self.p
        alpha = np.zeros(len(u), F)
        count = max(1, int(p.count))
        for j in range(count):
            base = self.phase + j / count
            if p.bounce:
                head = float(triangle(base))
                sign = 1.0 if (base % 2.0) < 1.0 else -1.0
                lvl = comet(u, head, p.length, p.tail, sign, False)
            else:
                lvl = comet(u, base % 1.0, p.length, p.tail, 1.0, True)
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
    total = int(gen.phase * SIM_RATE)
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
        st = self.state.setdefault(seed, {"heat": np.zeros(max(n, 3), np.float32),
                                          "rng": np.random.default_rng(seed)})
        heat, rng = st["heat"], st["rng"]
        if len(heat) != max(n, 3):
            heat = st["heat"] = np.zeros(max(n, 3), np.float32)
        m = len(heat)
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

    def render(self, u, seed):
        p = self.p
        n = len(u)
        st = self.state.setdefault(seed, {"trail": np.zeros(max(n, 2), np.float32),
                                          "rng": np.random.default_rng(seed)})
        trail, rng = st["trail"], st["rng"]
        if len(trail) != max(n, 2):
            trail = st["trail"] = np.zeros(max(n, 2), np.float32)
        m = len(trail)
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

    def take_state(self, other):
        super().take_state(other)
        for k in ("flash", "started", "first", "rclock", "period"):
            if hasattr(other, k):
                setattr(self, k, getattr(other, k))

    def update(self, dt, ctx, tempo=1.0):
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
        self.error: str | None = None

    def take_state(self, other):
        super().take_state(other)
        for k in ("sec", "kick", "drop"):
            if hasattr(other, k):
                setattr(self, k, getattr(other, k))

    def advance(self, dt, ctx):
        pass

    def update(self, dt, ctx, tempo=1.0):
        super().update(dt, ctx, tempo)
        self.sec += dt
        trig = ctx.triggers
        self.kick = 1.0 if "beat" in trig else max(0.0, self.kick - dt / 0.25)
        self.drop = 1.0 if "drop" in trig else max(0.0, self.drop - dt / 2.0)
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


GENERATORS: dict[str, type[Generator]] = {
    "gradient": Gradient, "wave": Wave, "chase": Chase, "noise": Noise, "twinkle": Twinkle,
    "fire": Fire, "candle": Candle, "theater": Theater, "meteor": Meteor, "lightning": Lightning,
    "strobe": Strobe, "formula": Formula,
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

    def advance(self, dt: float, ctx: ModContext | None = None) -> None:
        ctx = ctx or ModContext()
        vals = self.mod.values(dt, ctx)
        self.brightness = vals.get("brightness", self.effect.brightness)
        self.speed = vals.get("speed", self.effect.speed)
        for g in self.gens:
            g.update(dt, ctx, self.speed)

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

    def render(self, u: np.ndarray, seed: int = 0) -> np.ndarray:
        n = len(u)
        out = np.zeros((n, 3), F)
        for g in self.gens:
            p = g.p
            if not p.enabled or p.opacity <= 0:
                continue
            rgb, a = g.render(transform_u(u, p.direction), seed)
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
        return np.clip(out * self.brightness, 0.0, 1.0).astype(F)
