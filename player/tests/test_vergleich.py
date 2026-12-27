"""Der Player muss dasselbe Bild senden wie die Lichtsteuerung: Byte für Byte mit dem Original verglichen.

Die Party-Datei kommt aus party.pack, die Vergleichsbilder rechnet engine.Engine selbst (_tick, ohne Netz)."""

import itertools
import json
import math
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

PLAYER = Path(__file__).resolve().parents[1]
APP = PLAYER.parent / "lichtsteuerung"
sys.path.insert(0, str(APP))

from lichtsteuerung import engine as engine_mod  # noqa: E402
from lichtsteuerung import party  # noqa: E402
from lichtsteuerung.geometry import place  # noqa: E402
from lichtsteuerung.effects.library import _parse  # noqa: E402
from lichtsteuerung.effects.model import SYNC_BARS, Effect  # noqa: E402
from lichtsteuerung.effects.modulation import ModContext, ModState  # noqa: E402
from lichtsteuerung.effects.validate import validate_effect  # noqa: E402
from lichtsteuerung.models import ChainItem, Device, Geometry, Mount, Psu, Settings  # noqa: E402

LIBRARY = {f.stem: _parse(json.loads(f.read_text(encoding="utf-8")))
           for f in sorted((APP / "daten" / "effects").glob("*.json"))}
BANDS = ("sub", "bass", "mid", "high", "snare", "volume", "synth", "vocal", "hihat")
SECTIONS = ("drop", "breakdown", "quiet", "buildup", "normal")
FRAMES = 300
KEEP = list(range(0, FRAMES, 5))


def music(seed=0, bpm=174.0):
    """5 s Musik zum Durchrechnen: DnB-Takt, Pegel, Abschnitte, Fader und unruhige Bildabstände."""
    rng = np.random.default_rng(seed)
    beat, out, low, mid = 3.37, [], 0.0, 0.0
    for k in range(FRAMES):
        dt = float(rng.uniform(0.014, 0.021))
        was, beat = beat, beat + dt * bpm / 60
        crossed = lambda every, at=0.0: math.floor((was - at) / every) < math.floor((beat - at) / every)
        kick, snare = crossed(4) or crossed(4, 2.5), crossed(4, 1) or crossed(4, 3)
        low = 1.0 if kick else low * math.exp(-dt / 0.15)
        mid = 0.9 if snare else mid * math.exp(-dt / 0.2)
        trig = {n for n, on in (("beat", crossed(1)), ("bar", crossed(4)), ("drop", crossed(16)), ("kick_hit", kick),
                                ("snare_hit", snare), ("hihat_on", crossed(8)), ("vocal_on", crossed(16, 6))) if on}
        lv = {"sub": low, "bass": low * 0.9, "mid": mid, "snare": mid, "high": 0.5 + 0.5 * math.sin(beat * 3),
              "volume": 0.3 + 0.6 * low, "synth": 0.4, "vocal": 0.2 + 0.2 * math.sin(beat), "hihat": mid * 0.5}
        out.append((dt, ModContext(levels=lv, triggers=frozenset(trig), buildup=(k % 200) / 200, beat_pos=beat, bpm=bpm,
                                   faders=(0.2, 0.8, k / FRAMES, 0.5), section=SECTIONS[k // 60])))
    return out


MUSIC = [music(), music(1, 90.0)]


def tube(i, **kw):
    wall = Mount(surface="wall2", along_m=1.0 + i, height_m=1.3, angle=90.0, flip=i % 3 == 2)
    return Device(**{"id": f"roehre-{i}", "host": f"10.0.0.{i + 1}", "pixel_count": 144, "type": "roehre", "psu": "netz",
                     "geometry": Geometry(length_m=1.0, mount=wall), **kw})


def rig(limits=True):
    """Fünf Röhren an der Wand (eine kürzer, eine mit Farbabgleich) und ein Streifen aus zwei Segmenten."""
    s = Settings()
    devices = [tube(0), tube(1, color_gain=(1.0, 0.8, 0.6)), tube(2, pixel_count=60, max_brightness=0.7),
               tube(3, psu=None, current_limit_a=1.2), tube(4),
               Device(id="streifen", host="10.0.0.9", pixel_count=50, psu="netz"),
               Device(id="streifen.1", controller="streifen", start=2, pixel_count=20,
                      geometry=Geometry(position=(2.0, 1.0, 2.0))),
               Device(id="streifen.2", controller="streifen", start=30, pixel_count=7,
                      geometry=Geometry(position=(3.0, 1.0, 2.2), rotation=(0, 90, 0)))]
    amps = 12
    if not limits:   # nichts, was Unterschiede verdecken könnte: kein Gamma, kein Strommangel
        s.color.gamma, amps = 1.0, 1000
        devices = [d.model_copy(update={"current_limit_a": 1000}) for d in devices]
    return s, [place(d, s) for d in devices], [Psu(id="netz", rated_current_a=amps)]


class Capture:
    """Nimmt entgegen, was die Engine senden würde."""

    def __init__(self):
        self.sent = {}

    def send(self, addr, rgb):
        self.sent[addr] = rgb
        return True


def original(effect, setup, song, target="*", master=1.0):
    """Bytes je WLED-Gerät für jedes behaltene Bild, aus der echten Engine."""
    settings, devices, psus = setup
    ModState._salt = 0   # der Zufall der Modulationen hängt an einem fortlaufenden Zähler
    cap, feed = Capture(), iter(song)
    spec = ({"effect": "probe"}, effect)
    eng = engine_mod.Engine(settings, devices, psus, resolve=lambda d: (d.host, d.ddp_port), sender=cap,
                            assignments={target: spec}, context=lambda dt: next(feed)[1])
    eng._master = master
    layers = effect.layers
    for g in {id(a): a for a in eng._assign.values()}.values():
        # Richtungswechsel würfeln im Original jedes Mal neu: hier mit demselben Startwert wie der Player
        salt = 0
        for gen, layer in zip(g.compiled.gens, layers, strict=True):
            salt += len(layer.mods)
            gen.rng = np.random.default_rng(salt)
    order = [(c.host, c.ddp_port) for c in eng._rig.controllers]
    out = []
    for k, (dt, _) in enumerate(song):
        eng._tick(dt)
        if k in KEEP:
            out.append(np.concatenate([np.frombuffer(cap.sent[a], np.uint8) if a in cap.sent else
                                       np.zeros(c.pixel_count * 3, np.uint8)
                                       for a, c in zip(order, eng._rig.controllers)]))
    return np.array(out).astype(int)


@pytest.fixture(scope="session")
def binary():
    subprocess.run(["cargo", "build", "--release", "--quiet"], cwd=PLAYER, check=True)
    return PLAYER / "target" / "release" / "licht-player"


def player(binary, tmp_path, setup, effects, jobs):
    """Bilder des Players: je Auftrag ein Feld (Bild, Byte)."""
    data, problems = party.pack(*setup, [("", k, [(None, e.name, e)]) for k, e in effects.items()])
    assert problems == []
    f = tmp_path / "party.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    songs = [[{"dt": dt, "levels": c.levels, "triggers": sorted(c.triggers), "buildup": c.buildup, "beat": c.beat_pos,
               "bpm": c.bpm, "faders": c.faders, "section": c.section} for dt, c in song] for song in MUSIC]
    order = json.dumps({"music": songs, "jobs": [{"preset": None, "keep": KEEP, "music": 0, **j} for j in jobs]})
    raw = subprocess.run([binary, "rendern", f], input=order.encode(), capture_output=True, check=True).stdout
    size = sum(c["leds"] for c in data["controllers"]) * 3
    return np.frombuffer(raw, np.uint8).reshape(len(jobs), -1, size).astype(int)


def compare(name, got, want):
    diff = np.abs(got - want)
    share = float((diff > 1).mean())
    moving = np.abs(np.diff(want, axis=0)).mean()
    print(f"{name}: gleich {(diff == 0).mean():.4%}, mehr als 1 daneben {share:.4%}, größte {diff.max()} "
          f"(Helligkeit {want.mean():.1f}, Bewegung {moving:.2f})")
    return share


# Rundung: Ein Wert darf um 1 von 255 daneben liegen. Mehr nur ganz selten, wenn ein Pixel genau auf einer harten Kante
# liegt und numpy die letzte Stelle anders rundet.
ALLOWED = 0.0005


def check(binary, tmp_path, effects, setup=None):
    """Diese Effekte einmal im Player und einmal im Original rechnen und vergleichen."""
    setup = setup or rig(limits=False)
    got = player(binary, tmp_path, setup, effects, [{"effect": k} for k in effects])
    shares = {k: compare(k, g, original(e, setup, MUSIC[0])) for (k, e), g in zip(effects.items(), got)}
    assert {k: s for k, s in shares.items() if s > ALLOWED} == {}


@pytest.mark.parametrize("part", range(10))
def test_every_effect_of_the_library(binary, tmp_path, part):
    check(binary, tmp_path, dict(itertools.islice(LIBRARY.items(), part, None, 10)))


# ---------- Was die Bibliothek nicht nutzt: zufällig zusammengestellte Effekte ----------

FORMULAS = ["x + t", "wave(x * 3 - t) * bass", "noise(x * 8, t) * (0.4 + kick)", "tri(x * 2 + sec) ** 2", "beat", "rnd * dev",
            "smooth(0.2, 0.8, x) * (1 - bar)", "1 if x < volume else 0.1", "fract(i / 7 - t) * drop + b * 0.3",
            "clamp(sin(x * tau + sec * 2) * a + buildup)", "step(x, mid) * f3", "abs(x - 0.5) % (0.1 + high) * n / 60"]
SPREADS = ("normal", "same", "mirror", "offset", "long")


def random_layer(rng, kind):
    """Ebene dieser Art mit zufälligen Werten aus dem erlaubten Bereich jedes Feldes."""
    from lichtsteuerung.effects.model import LAYER_TYPES
    from lichtsteuerung.effects.modulation import field_range
    model = LAYER_TYPES[kind]
    d, numbers = {"generator": kind}, []
    for name, f in model.model_fields.items():
        if f.annotation in (float, int):
            numbers.append(name)
            lo, hi = field_range(model, name)
            # eher in der Nähe des Standards als irgendwo im Bereich
            v = f.default + (rng.random() - 0.5) * 0.4 * (hi - lo) * rng.choice([0, 0.2, 1])
            d[name] = f.annotation(min(hi, max(lo, v)))
        elif f.annotation is bool and name != "enabled":
            d[name] = bool(rng.random() < 0.5)
    pick = lambda values: str(rng.choice(values))
    d["blend"] = pick(["normal", "add", "multiply", "mask"])
    d["direction"] = pick(["forward", "backward", "center_out", "center_in"])
    d["sync"] = pick(["free", "free", *SYNC_BARS])
    d["opacity"] = float(rng.uniform(0.5, 1))
    if "flip_on" in model.model_fields and rng.random() < 0.6:
        d.update(flip_on=pick(["kick_hit", "beat", "bass", "fader3", "hihat_on"]), flip_max=float(rng.choice([0, 3])))
    if "trigger" in model.model_fields:
        d["trigger"], d["origin"] = pick(["time", "beat", "kick_hit"]), pick(["random", "center", "start", "end"])
    if kind == "formula":
        d["color"], d["bright"] = pick(FORMULAS), pick(FORMULAS)
    elif "colors" in model.model_fields:
        d["colors"] = [f"#{int(rng.integers(0x1000000)):06x}" for _ in range(rng.integers(1, 6))]
    d["mods"] = [random_mod(rng, pick(numbers)) for _ in range(rng.integers(0, 3))]
    return d


def random_mod(rng, param):
    from lichtsteuerung.effects.model import MOD_SOURCE_LABELS
    pick = lambda values: str(rng.choice(values))
    return {"param": param, "source": pick([*MOD_SOURCE_LABELS, "lfo", "lfo", "random", "bass", "sub", "fehlt"]),
            "amount": float(rng.uniform(-0.5, 0.5)), "invert": bool(rng.random() < 0.3),
            "attack": float(rng.choice([0, 0.01, 0.4])), "attack_unit": pick(["s", "beats", "bars"]),
            "release": float(rng.choice([0, 0.3, 2])), "release_unit": pick(["s", "beats", "bars"]),
            "rate": float(rng.uniform(0.1, 3)), "sync": pick(["free", *SYNC_BARS]),
            "shape": pick(["sine", "triangle", "saw", "square"])}


def random_effect(seed):
    from lichtsteuerung.effects.model import LAYER_TYPES
    rng = np.random.default_rng(seed)
    kinds = list(LAYER_TYPES)
    # jede Art kommt gleich oft als unterste Ebene dran, dort sieht man sie am besten
    layers = [random_layer(rng, kinds[seed % len(kinds)])]
    layers[0].update(blend="normal", opacity=1.0)
    layers += [random_layer(rng, str(rng.choice(kinds))) for _ in range(rng.integers(0, 3))]
    mods = [random_mod(rng, str(rng.choice(["brightness", "speed"]))) for _ in range(rng.integers(0, 2))]
    return validate_effect({"name": f"Zufall {seed}", "layers": layers, "mods": mods, "brightness": 1.0,
                            "speed": float(rng.choice([1, 0.6, 1.7])), "spread": SPREADS[seed // len(kinds) % 5],
                            "offset": float(rng.uniform(0.05, 0.6))})[0]


@pytest.mark.parametrize("part", range(20))
def test_random_effects(binary, tmp_path, part):
    """Jede Ebenen-Art mit jeder Verteilung auf die Geräte, dazu Takt, Richtungswechsel und Modulationen."""
    check(binary, tmp_path, {f"zufall-{s}": random_effect(s) for s in range(part, 200, 20)})


# ---------- Geräte, Strom, Dauerbetrieb ----------

def some(*kinds):
    """Ein paar gut sichtbare Effekte, einer je Verteilung."""
    out = {}
    for spread in SPREADS:
        for kind in kinds:
            layer = {"generator": kind, "opacity": 0.9, "mods": [{"param": "opacity", "source": "lfo", "amount": -0.4}]}
            out[f"{kind}-{spread}"] = validate_effect({"name": kind, "spread": spread, "layers": [
                {"generator": "gradient", "colors": ["#ffffff", "#8040ff"]}, layer]})[0]
    return out


def test_power_limits_gamma_and_master(binary, tmp_path):
    """Mit Gamma, Farbabgleich, Geräte- und Netzteilgrenze: gleich hell, und nie über dem Budget."""
    setup, effects = rig(), some("chase", "fire")
    got = player(binary, tmp_path, setup, effects, [{"effect": k, "master": m} for k in effects for m in (1.0, 0.6)])
    for (k, m), g in zip(itertools.product(effects, (1.0, 0.6)), got):
        assert compare(f"{k} {m}", g, original(effects[k], setup, MUSIC[0], master=m)) <= ALLOWED
    ma = got.sum(axis=2) / 255 * setup[0].power.ma_per_channel
    assert ma.max() > 5000 and ma.max() < 12_000 * 0.8 + 1200 + 1


def random_rig(seed):
    """Geräte jeder Form, kreuz und quer im Raum, manche ohne Platz, dazu teils eine eingestellte Reihenfolge."""
    rng = np.random.default_rng(seed)
    s, devices = Settings(), []
    s.color.gamma = 1.0
    for i in range(int(rng.integers(1, 9))):
        shape, n = str(rng.choice(["line", "line", "matrix", "cylinder", "point"])), int(rng.integers(1, 90))
        where = str(rng.choice(["wall1", "wall2", "wall3", "wall4", "ceiling", "floor", "free", "none"]))
        pos = tuple(np.round(rng.uniform(0, 2.5, 3), 2).tolist())
        mount = None if where in ("free", "none") else Mount(surface=where, along_m=float(rng.uniform(0, 4)), height_m=pos[2],
                                                             angle=float(rng.choice([0, 90, 30])), flip=bool(rng.random() < 0.5))
        geo = Geometry(shape=shape, mount=mount, position=(0, 0, 0) if where == "none" else pos,
                       rotation=(0, float(rng.choice([0, -90, 45])), float(rng.choice([0, 90]))),
                       **({"width": 7, "height": n // 7 + 1, "serpentine": bool(rng.random() < 0.5)} if shape == "matrix" else {}))
        devices.append(Device(id=f"g{i}", host=f"10.0.1.{i + 1}", pixel_count=n, current_limit_a=1000, geometry=geo,
                              enabled=i == 0 or bool(rng.random() < 0.85),
                              type=str(rng.choice(["roehre", "fackel"])), groups=["links"] if rng.random() < 0.7 or i == 0 else []))
    if seed % 3 == 0:
        s.chain = [ChainItem(id=d.id, reverse=bool(rng.random() < 0.5)) for d in rng.permutation(devices)[:3]]
    return s, [place(d, s) for d in devices], []


@pytest.mark.parametrize("part", range(4))
def test_order_in_the_room(binary, tmp_path, part):
    """Versetzt und Ein langes hängen an der Reihenfolge der Geräte: die muss für jede Anordnung dieselbe sein."""
    for seed in range(part, 40, 4):
        setup = random_rig(seed)
        effects = {k: e for k, e in some("chase", "noise").items() if k.endswith(("mirror", "offset", "long"))}
        group = [d.id for d in setup[1] if "links" in d.groups]
        got = player(binary, tmp_path, setup, effects, [{"effect": k, "units": group, "keep": KEEP[:10]} for k in effects])
        for (k, e), g in zip(effects.items(), got):
            assert compare(f"{seed} {k}", g, original(e, setup, MUSIC[0][:KEEP[9] + 1], "group:links")) <= ALLOWED


def test_still_the_same_after_six_hours(binary, tmp_path):
    hours = [(21_600.0, MUSIC[0][0][1])] + MUSIC[0][:100]
    later = [(dt, replace(c, beat_pos=c.beat_pos + 62_640)) for dt, c in hours]
    MUSIC.append(later)
    effects = some("noise", "plasma", "drip", "sparks", "fire", "strobe") | {"formel": validate_effect(
        {"name": "Formel", "layers": [{"generator": "formula", "bright": "wave(x * 3 - t) * noise(x * 5, sec)"}]})[0]}
    try:
        setup, keep = rig(limits=False), KEEP[:20]
        got = player(binary, tmp_path, setup, effects, [{"effect": k, "music": len(MUSIC) - 1, "keep": keep} for k in effects])
        for (k, e), g in zip(effects.items(), got):
            assert compare(k, g, original(e, setup, later[:keep[-1] + 1])) <= ALLOWED
    finally:
        MUSIC.remove(later)


def test_comparison_notices_small_differences(binary, tmp_path):
    a, b = (validate_effect({"name": "Lauf", "layers": [{"generator": "chase", "speed": v}]})[0] for v in (0.5, 0.52))
    setup = rig(limits=False)
    got = player(binary, tmp_path, setup, {"a": a}, [{"effect": "a"}])
    assert compare("absichtlich falsch", got[0], original(b, setup, MUSIC[0])) > ALLOWED * 10


def test_broken_files_get_a_clear_message(binary, tmp_path):
    def message(text):
        f = tmp_path / "party.json"
        f.write_text(text, encoding="utf-8")
        r = subprocess.run([binary, "pruefen", f], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 1 and "panicked" not in r.stderr
        return r.stderr
    data, _ = party.pack(*rig(), [("", "a", [(None, "Lauf", some("chase")["chase-normal"])])])
    whole = json.dumps(data)
    assert "beschädigt" in message(whole[:-20])
    assert "keine Party-Datei" in message("{}")
    assert "Format 99" in message(json.dumps({**data, "format": 99}))
    assert "unvollständig" in message(json.dumps({k: v for k, v in data.items() if k != "gamma"}))
    assert "unbekannte Ebenen-Art „neu“" in message(whole.replace('"generator": "chase"', '"generator": "neu"'))
    assert "keine Effekte" in message(json.dumps({**data, "effects": []}))
