"""Ein Effekt auf mehreren Geräten: gleich, gespiegelt, versetzt, ein langes Gerät (effects/spread.py),
und die Reihenfolge der Geräte im Raum (geometry.room_chain)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from lichtsteuerung import geometry
from lichtsteuerung.effects.model import GENERATOR_LABELS, LAYER_TYPES, Effect, compact
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.presets import apply, diff
from lichtsteuerung.effects.render import CompiledEffect
from lichtsteuerung.effects.spread import Group, Slot, beat_grid
from lichtsteuerung.engine import Engine
from lichtsteuerung.models import ChainItem, Device, Settings

N = 60
U = np.linspace(0, 1, N, dtype=np.float32)
DATA = Path(__file__).parent.parent / "daten"


def group(k=5, n=N, kind="roehre", **kw) -> Group:
    return Group([Slot(np.linspace(0, 1, n, dtype=np.float32), 100 + i, kind, **kw) for i in range(k)])


def fx(*layers, **kw) -> CompiledEffect:
    return CompiledEffect(Effect.model_validate({"name": "T", "layers": list(layers), **kw}))


def run(c: CompiledEffect, g: Group, seconds=2.0, bpm=120.0, fps=60, trig=frozenset()):
    """Eine Weile laufen lassen wie die Engine (rechnen in jedem Bild), letztes Bild zurück."""
    dt, beat, out = 1 / fps, 0.0, None
    for _ in range(int(seconds * fps)):
        beat += dt * bpm / 60
        c.advance(dt, ModContext(beat_pos=beat, bpm=bpm, triggers=trig))
        out = c.render_on(g)[0]
    return out


def same(a, b) -> bool:
    return np.allclose(a, b, atol=1e-5)


@pytest.mark.parametrize("gen", list(LAYER_TYPES))
def test_same_and_mirror_for_every_layer_type(gen):
    """„Gleich“ ist wirklich gleich, auch bei Zufall. Gespiegelt ist dasselbe Bild andersherum."""
    layer = {"generator": gen, "speed": 1} if "speed" in LAYER_TYPES[gen].model_fields else {"generator": gen}
    f = run(fx(layer, spread="same"), group())
    assert all(same(f[0], x) for x in f)
    f = run(fx(layer, spread="mirror"), group())
    assert same(f[0], f[2]) and same(f[0], f[4])
    assert same(f[0][::-1], f[1]) and same(f[1], f[3])


@pytest.mark.parametrize("gen", list(LAYER_TYPES))
def test_offset_makes_every_layer_type_differ(gen):
    """Versetzt: irgendwann in zwei Sekunden unterscheiden sich alle Geräte, bei jeder Ebenen-Art."""
    extra = {"ripple": {"trigger": "time", "origin": "start", "rate": 2}, "lightning": {"frequency": 5},
             "gradient": {"speed": 0.5}}
    layer = {"generator": gen, **extra.get(gen, {})}
    c, g = fx(layer, spread="offset"), group()
    far = np.zeros((5, 5))
    beat = 0.0
    for _ in range(240):
        beat += 1 / 30
        c.advance(1 / 60, ModContext(beat_pos=beat))
        f = c.render_on(g)[0]
        for i in range(5):
            for j in range(i):
                far[i, j] = max(far[i, j], float(np.abs(f[i] - f[j]).max()))
    assert all(far[i, j] > 0.1 for i in range(5) for j in range(i)), GENERATOR_LABELS[gen]


def test_normal_is_unchanged():
    """Standard: jedes Gerät rechnet wie ein einzelnes mit seinem eigenen Zufall."""
    e = {"generator": "noise"}, {"generator": "chase", "blend": "add"}
    c = fx(*e)
    f = run(c, group())
    for i in range(5):
        assert same(f[i], c.render(U, 100 + i))
    assert not same(f[0], f[1])
    assert "spread" not in compact(c.effect) and "offset" not in compact(c.effect)   # alte Dateien bleiben gleich


def test_offset_is_the_same_effect_a_bit_earlier():
    """Gerät k zeigt, was das erste vor k × 0,38 Durchläufen gezeigt hat."""
    layer = {"generator": "chase", "speed": 0.5}
    seen, c, g = [], fx(layer, spread="offset", offset=0.25), group(3)
    for _ in range(300):
        c.advance(0.01, ModContext())
        seen.append(c.render_on(g)[0])
    # 0,25 Durchläufe bei 0,5 pro Sekunde = 0,5 s = 50 Bilder
    assert np.abs(seen[299][1] - seen[249][0]).max() < 1e-3
    assert np.abs(seen[299][2] - seen[199][0]).max() < 1e-3


def test_offset_keeps_layers_of_equal_speed_together():
    """Maske und Farbe mit gleichem Tempo bleiben auf jedem Gerät passend zueinander, auch bei anderer Art."""
    layers = [{"generator": "gradient", "colors": ["#ff0000", "#0000ff"], "wrap": True, "speed": 0.4},
              {"generator": "chase", "speed": 0.4, "count": 2, "blend": "mask"}]
    c, g = fx(*layers, spread="offset"), group()
    c.advance(1.0, ModContext())
    lags = [c.where(g, i)["ph"] for i in range(1, 5)]
    assert all(a == pytest.approx(b) for a, b in lags)
    assert lags[0][0] == pytest.approx(0.38)


def test_offset_does_not_jump_when_speed_changes():
    """Musik am Tempo oder ein anderer Tempo-Faktor verschiebt den Abstand zwischen den Geräten nicht."""
    c = fx({"generator": "gradient", "speed": 0.3, "mods": [{"param": "speed", "source": "bass", "amount": 0.5}]},
           spread="offset")
    g = group(2)
    a = c.where(g, 1)["ph"]
    c.advance(0.1, ModContext(levels={"bass": 1.0}))
    assert c.where(g, 1)["ph"] == a


def test_static_layers_stay_where_they_are():
    """Eine stehende Ebene (z. B. Maske für die obere Hälfte) wandert durch den Versatz nicht."""
    f = run(fx({"generator": "gradient", "speed": 0, "colors": ["#000000", "#ffffff"]}, spread="offset"), group())
    assert all(same(f[0], x) for x in f)


@pytest.mark.parametrize("cycle, grid", [(4, 1), (8, 2), (2, 0.5), (1, 0.25), (0.5, 0.25), (16, 4), (4 / 3, 0.25), (3, 0.5)])
def test_beat_grid(cycle, grid):
    assert beat_grid(cycle) == grid


def test_synced_layers_shift_by_whole_beats():
    """1 Takt pro Durchlauf: jedes Gerät liegt ganze Beats zurück, schnelle Ebenen im selben Effekt bleiben auf dem Beat."""
    c = fx({"generator": "chase", "sync": "1", "speed": 1}, {"generator": "wave", "sync": "1/4", "speed": 1},
           spread="offset")
    g = group()
    assert [c.lag(i).beats if i else 0 for i in range(5)] == [0, 2, 3, 5, 6]
    c.advance(0.1, ModContext(beat_pos=9.3))
    for i in range(1, 5):
        ph = c.where(g, i)["ph"]
        assert (ph[0] * 4) % 1 == pytest.approx(0) and ph[1] % 1 == pytest.approx(0)


def test_strobe_in_time_flashes_everywhere_at_once():
    """Blitze im Takt bleiben gleichzeitig, frei laufende werden versetzt."""
    def lit(**layer):
        c, g, rows = fx({"generator": "strobe", **layer}, spread="offset"), group(), []
        for k in range(1, 121):
            c.advance(1 / 60, ModContext(beat_pos=k / 30))
            rows.append([f.max() > 0.5 for f in c.render_on(g)[0]])
        return np.array(rows[30:])
    tied = lit(sync="1/4", speed=2)
    assert tied.any() and all((tied[:, 0] == tied[:, i]).all() for i in range(5))
    loose = lit(speed=4)
    assert all(loose[:, i].sum() >= 5 for i in range(5))   # jedes blitzt gleich oft …
    assert not (loose[:, 0] & loose[:, 1]).any()           # … aber nicht zur selben Zeit


def test_music_stays_together():
    """Kick, Pegel und Drop wirken auf versetzten Geräten im selben Bild."""
    c = fx({"generator": "formula", "color": "0", "bright": "bass * kick", "colors": ["#ffffff"]}, spread="offset")
    g = group()
    c.advance(1 / 60, ModContext(levels={"bass": 0.8}, triggers=frozenset({"beat"}), beat_pos=1.0))
    f = c.render_on(g)[0]
    assert all(same(f[0], x) for x in f) and f[0].max() == pytest.approx(0.8, abs=1e-3)


def test_lfo_runs_offset_too():
    """Ein Effekt, der nur per LFO atmet, atmet auf versetzten Geräten nacheinander."""
    layer = {"generator": "gradient", "speed": 0, "colors": ["#ffffff"], "opacity": 0,
             "mods": [{"param": "opacity", "source": "lfo", "rate": 0.5, "amount": 1, "release": 0}]}
    f = run(fx(layer, spread="offset"), group())
    lv = [float(x.max()) for x in f]
    assert len({round(x, 2) for x in lv}) >= 4
    assert len({round(float(x.max()), 3) for x in run(fx(layer), group())}) == 1
    whole = {"mods": [{"param": "brightness", "source": "lfo", "rate": 0.5, "amount": 1, "release": 0}], "brightness": 0}
    f = run(fx({"generator": "gradient", "speed": 0, "colors": ["#ffffff"]}, spread="offset", **whole), group())
    assert len({round(float(x.max()), 2) for x in f}) >= 4


def test_long_runs_through_all_devices():
    """Ein langes: ein Lauflicht ist immer nur auf einem Gerät (bzw. an der Naht auf zweien) und kommt überall vorbei."""
    c, g = fx({"generator": "chase", "length": 0.05, "tail": 0, "speed": 0.5}, spread="long"), group()
    order = []
    for _ in range(200):
        c.advance(0.01, ModContext())
        on = [i for i, f in enumerate(c.render_on(g)[0]) if f.max() > 0.5]
        assert 1 <= len(on) <= 2
        order.append(on[-1] if on != [0, 4] else 0)
    assert [k for i, k in enumerate(order) if i == 0 or order[i - 1] != k][:5] == [0, 1, 2, 3, 4]


@pytest.mark.parametrize("gen", list(LAYER_TYPES))
def test_long_equals_one_long_device(gen):
    """Fünf Geräte am Stück zeigen genau, was ein einziges mit allen Pixeln zeigen würde, auch umgedreht eingebaute."""
    layer = {"generator": gen}
    slots = [Slot(U, 100 + i, reverse=i % 2 == 1) for i in range(5)]
    many = run(fx(layer, spread="long"), Group(slots))
    one = run(fx(layer, spread="long"), Group([Slot(np.linspace(0, 1, 5 * N, dtype=np.float32), 7)]))[0]
    joined = np.concatenate([f[::-1] if s.reverse else f for f, s in zip(many, slots)])
    assert np.abs(joined - one).max() < 2e-2


def test_long_shares_by_length():
    g = Group([Slot(U, 1, length=1.0), Slot(U, 2, length=3.0)])
    assert g.cut(g.chain, 0)[-1] == pytest.approx(0.25, abs=0.01)
    assert g.cut(g.chain, 0)[0] == 0 and g.cut(g.chain, 1)[-1] == pytest.approx(1)


def test_mirror_counts_per_type_and_different_lengths():
    """Fackeln zwischen den Röhren bringen das Abwechseln nicht durcheinander, verschiedene Pixelzahlen auch nicht."""
    short = np.linspace(0, 1, 30, dtype=np.float32)
    g = Group([Slot(U, 1, "roehre"), Slot(short, 2, "fackel"), Slot(U, 3, "roehre"), Slot(short, 4, "roehre")])
    assert g.rank == [0, 0, 1, 2]
    for gen in ("fire", "meteor", "chase"):
        f = run(fx({"generator": gen, "speed": 1}, spread="mirror"), g)
        assert same(f[2], f[0][::-1]) and len(f[1]) == 30


def test_presets_can_change_the_spread():
    base = Effect(name="A", layers=[{"generator": "chase"}])
    ch = diff(base, base.model_copy(update={"spread": "offset", "offset": 0.2}))
    assert ch == {"spread": "offset", "offset": 0.2}
    assert apply(base, ch).spread == "offset"


# ---------- Reihenfolge im Raum ----------


def tube(i, **mount):
    m = {"surface": "wall1", "height_m": 1.3, "angle": 90.0, **mount}
    return geometry.place(Device(id=i, host="h", pixel_count=144, type="roehre",
                                 geometry={"shape": "line", "length_m": 1.0, "mount": m}), Settings())


def test_room_order_follows_the_walls():
    """Wie in Jans Raum: drei Röhren an Wand 1, zwei an Wand 2, die Liste ist durcheinander."""
    devs = [tube("r1", surface="wall2", along_m=1.2), tube("r2", surface="wall2", along_m=2.3),
            tube("r5", along_m=4.3), tube("r4", along_m=1.3), tube("r3", along_m=3.1),
            Device(id="fackel", host="h", pixel_count=10, geometry={"shape": "point"})]
    chain = geometry.room_chain(devs, Settings())
    assert [d.id for d, _ in chain] == ["r4", "r3", "r5", "r1", "r2", "fackel"]
    # senkrecht nebeneinander: im Zickzack, das Licht springt oben bzw. unten zur nächsten
    assert [r for _, r in chain][:5] == [False, True, False, True, False]
    assert geometry.way(devs[0], False, Settings()) == "von unten nach oben"
    assert geometry.way(devs[0], True, Settings()) == "von oben nach unten"


def test_room_order_starts_after_the_largest_gap():
    """Geräte an Wand 4 und Wand 1 hängen über die Ecke zusammen, die Reihe beginnt an Wand 4."""
    devs = [tube("a", along_m=0.5), tube("b", along_m=1.5), tube("c", surface="wall4", along_m=3.0)]
    assert [d.id for d, _ in geometry.room_chain(devs, Settings())] == ["c", "a", "b"]


def test_ceiling_row_runs_straight_through():
    """Röhren hintereinander an der Decke laufen alle in dieselbe Richtung, auch eine umgedreht montierte."""
    def ceil(i, x, rot=0.0):
        return geometry.place(Device(id=i, host="h", pixel_count=60, geometry={
            "shape": "line", "length_m": 1.0, "position": [x, 2.0, 0], "rotation": [0, 0, rot],
            "mount": {"surface": "ceiling"}}), Settings())
    chain = geometry.room_chain([ceil("b", 2.5, 180), ceil("a", 1.0), ceil("c", 4.0)], Settings())
    assert [(d.id, r) for d, r in chain] == [("a", False), ("b", True), ("c", False)]
    assert geometry.way(chain[1][0], True, Settings()) == "in der Draufsicht nach rechts"


def test_manual_order_wins():
    devs = [tube("a", along_m=1), tube("b", along_m=2), tube("c", along_m=3)]
    s = Settings(chain=[ChainItem(id="c", reverse=True), ChainItem(id="weg"), ChainItem(id="a")])
    assert [(d.id, r) for d, r in geometry.room_chain(devs, s)][:2] == [("c", True), ("a", False)]
    assert geometry.room_chain(devs, s)[2][0].id == "b"
    with pytest.raises(ValueError):
        Settings(chain=[ChainItem(id="a"), ChainItem(id="a")])


# ---------- Engine ----------


def engine(devs, effect, target="*", **settings):
    e = Engine(Settings(**settings), devs, [], resolve=lambda d: None,
               assignments={target: ({"effect": "x"}, Effect.model_validate(effect))})
    e._output = False
    return e


def shots(eng, ticks=30):
    for _ in range(ticks):
        eng._process_commands()
        eng._tick(1 / 60)
    return {k: np.frombuffer(v, np.uint8).reshape(-1, 3) for k, v in eng.preview().items()}


CHASE = {"name": "C", "layers": [{"generator": "chase", "color": "#ffffff", "length": 0.1, "speed": 0.7}]}


def test_engine_uses_the_room_order():
    devs = [tube("b", along_m=3), tube("a", along_m=1), tube("c", along_m=5)]
    p = shots(engine(devs, {**CHASE, "spread": "long"}), ticks=15)
    assert p["a"].max() > 200 and p["b"].max() == 0 and p["c"].max() == 0
    p = shots(engine(devs, {**CHASE, "spread": "long"}, chain=[{"id": "c"}]), ticks=15)
    assert p["c"].max() > 200 and p["a"].max() == 0


def test_engine_modes_and_disabled_devices():
    """Ausgeschaltete Geräte zählen beim Abwechseln nicht mit."""
    devs = [tube("a", along_m=1), tube("b", along_m=2).model_copy(update={"enabled": False}), tube("c", along_m=3)]
    p = shots(engine(devs, {**CHASE, "spread": "mirror"}))
    assert (p["a"] == p["c"][::-1]).all() and (p["a"] == p["b"]).all()
    p = shots(engine(devs, {**CHASE, "spread": "same"}))
    assert (p["a"] == p["c"]).all()
    p = shots(engine(devs, {**CHASE, "spread": "offset"}))
    assert (p["a"] != p["c"]).any()


def test_offset_lfo_with_a_disabled_device():
    """Ein ausgeschaltetes Gerät nimmt den anderen den Versatz von LFO und Zufall nicht weg."""
    e = {"name": "W", "spread": "offset", "layers": [{"generator": "gradient", "colors": ["#ffffff"], "opacity": 0.0, "mods": [
        {"param": "opacity", "source": "lfo", "amount": 1.0, "rate": 1.0, "attack": 0, "release": 0}]}]}
    devs = [tube("a", along_m=1), tube("b", along_m=2).model_copy(update={"enabled": False}), tube("c", along_m=3)]
    p = shots(engine(devs, e))
    assert abs(int(p["a"].max()) - int(p["c"].max())) > 20


def test_engine_frames_are_independent():
    """Baugleiche Geräte teilen sich die Rechnung, aber nicht das Bild (Helligkeit je Gerät)."""
    devs = [tube("a", along_m=1), tube("b", along_m=2).model_copy(update={"max_brightness": 0.5})]
    e = {"name": "W", "spread": "same", "layers": [{"generator": "gradient", "colors": ["#800000"]}]}
    p = shots(engine(devs, e))
    assert p["a"][:, 0].min() >= 126 and p["b"][:, 0].max() <= 66


def test_engine_broken_effect_stays_black_and_alive(monkeypatch):
    eng = engine([tube("a", along_m=1), tube("b", along_m=2)], {**CHASE, "spread": "same"})
    monkeypatch.setattr(CompiledEffect, "render_on", lambda *a, **k: 1 / 0)
    p = shots(eng)
    assert p["a"].max() == 0 and p["b"].max() == 0


@pytest.mark.parametrize("mode", ["same", "mirror", "offset", "long"])
def test_draft_layers_match_the_device(mode):
    """Streifen und Lupe zeigen die Ebenen des gewählten Geräts so, wie sie auf ihm liegen."""
    import base64
    devs = [tube("a", along_m=1), tube("b", along_m=2), tube("c", along_m=3)]
    eng = Engine(Settings(), devs, [], resolve=lambda d: None)
    eng._output = False
    eng.set_draft("*", Effect.model_validate({**CHASE, "spread": mode}))
    for dev in ("a", "b", "c"):
        eng.set_inspect(dev)
        for _ in range(7):
            eng._process_commands()
            eng.draft_preview()
            eng._tick(1 / 60)
        info = eng.draft_info()
        assert info["place"]["dev"] == dev and info["dl"]["dev"] == dev
        lit = np.frombuffer(base64.b64decode(info["dl"]["L"][0]["c"]), np.uint8).reshape(-1, 4)[:, 3]
        shown = np.frombuffer(eng.draft_preview()[dev], np.uint8).reshape(-1, 3)[:, 0]
        assert np.abs(lit.astype(int) - shown.astype(int)).max() <= 12


def test_library_effects_render_in_every_mode():
    """Alle Effekte aus dem Datenordner laufen in jeder Einstellung ohne Fehler und mit gültigen Werten."""
    g = group(3, 24)
    for f in sorted((DATA / "effects").glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for mode in ("same", "mirror", "offset", "long"):
            c = CompiledEffect(Effect.model_validate({**data, "spread": mode}))
            for x in run(c, g, seconds=0.2, fps=30):
                assert np.isfinite(x).all() and x.min() >= 0 and x.max() <= 1, (f.stem, mode)
