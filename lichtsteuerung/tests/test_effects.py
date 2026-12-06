"""Effekt-Format, Generatoren, Mischmodi, Modulation, Bibliothek, Geometrie, Prompt."""

import json
import subprocess

import numpy as np
import pytest

from lichtsteuerung.datastore import DataStore
from lichtsteuerung.effects.library import EffectLibrary, builtin_effects
from lichtsteuerung.effects.model import LAYER_TYPES, Effect, compact
from lichtsteuerung.effects.modulation import ModContext
from lichtsteuerung.effects.prompt import build_prompt
from lichtsteuerung.effects.render import CompiledEffect
from lichtsteuerung.effects.validate import EffectError, extract_json, validate_effect
from lichtsteuerung.geometry import local_layout, world_positions
from lichtsteuerung.models import Device, Settings

U = np.linspace(0, 1, 144, dtype=np.float32)


def eff(*layers, **kw):
    return Effect(name="t", layers=list(layers), **kw)


def run(effect, steps=1, dt=0.02, ctx=None, n=144):
    c = CompiledEffect(effect)
    for _ in range(steps):
        c.advance(dt, ctx or ModContext())
    return c.render(np.linspace(0, 1, n, dtype=np.float32), 7)


# ---------- Prüfung ----------

def test_lenient_fixes_ai_answer():
    text = """Klar, hier:
```json
{"name": "Glut", "brightness": 1.4, "extra": 1,
 "layers": [{"generator": "noise", "colors": ["000000", "#f40"], "speed": 99}]}
```"""
    e, warnings = validate_effect(extract_json(text), lenient=True)
    assert e.brightness == 1.0 and e.layers[0].speed == 10
    assert e.layers[0].colors == ["#000000", "#ff4400"]
    assert len(warnings) == 5


def test_strict_rejects_what_lenient_fixes():
    with pytest.raises(EffectError):
        validate_effect({"name": "x", "brightness": 2})


@pytest.mark.parametrize("data,msg", [
    ({"name": "x", "layers": [{"generator": "laser"}]}, "unbekannter Generator"),
    ({"name": "x", "layers": [{"colors": ["#ffffff"]}]}, "generator"),
    ({"name": "x", "layers": [{"generator": "wave", "mods": [{"param": "color", "source": "bass"}]}]}, "color"),
    ({"name": "x", "mods": [{"param": "opacity", "source": "bass"}]}, "brightness oder speed"),
])
def test_unfixable_errors(data, msg):
    with pytest.raises(EffectError, match=msg):
        validate_effect(data, lenient=True)


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('Text davor {"a": {"b": "}"}} und danach') == {"a": {"b": "}"}}
    with pytest.raises(EffectError):
        extract_json("kein json hier")


def test_compact_keeps_generator_and_roundtrips():
    e = eff({"generator": "chase", "mods": [{"param": "opacity", "source": "beat"}]})
    c = compact(e)
    assert c["layers"][0]["generator"] == "chase"
    assert c["layers"][0]["mods"][0] == {"param": "opacity", "source": "beat"}
    assert validate_effect(c)[0] == e


# ---------- Generatoren ----------

@pytest.mark.parametrize("gen", list(LAYER_TYPES))
@pytest.mark.parametrize("direction", ["forward", "backward", "center_out", "center_in"])
def test_generators_shape_and_range(gen, direction):
    for n in (1, 2, 144):
        out = run(eff({"generator": gen, "direction": direction}), steps=5, n=n)
        assert out.shape == (n, 3) and out.dtype == np.float32
        assert out.min() >= 0 and out.max() <= 1


def test_gradient_direction_and_single_color():
    out = run(eff({"generator": "gradient", "colors": ["#ff0000", "#0000ff"]}))
    assert out[0, 0] == pytest.approx(1) and out[-1, 2] == pytest.approx(1)
    out = run(eff({"generator": "gradient", "colors": ["#ff0000", "#0000ff"], "direction": "backward"}))
    assert out[0, 2] == pytest.approx(1)
    solid = run(eff({"generator": "gradient", "colors": ["#336699"]}))
    assert np.allclose(solid, solid[0])


def test_wave_zero_waves_is_uniform_breathing():
    out = run(eff({"generator": "wave", "waves": 0, "color": "#ffffff"}), steps=7)
    assert np.allclose(out, out[0])


def test_blend_modes():
    red = {"generator": "gradient", "colors": ["#ff0000"]}
    blue = {"generator": "gradient", "colors": ["#0000ff"]}
    half_white = {"generator": "gradient", "colors": ["#808080"]}
    assert run(eff(red, {**blue, "opacity": 0.5}))[0] == pytest.approx([0.5, 0, 0.5])
    assert run(eff(red, {**blue, "blend": "add"}))[0] == pytest.approx([1, 0, 1])
    assert run(eff(red, {**half_white, "blend": "multiply"}))[0] == pytest.approx([128 / 255, 0, 0])
    # Maske: Lauflicht lässt das Rot nur am Kopf durch
    masked = run(eff(red, {"generator": "chase", "blend": "mask", "speed": 0, "length": 0.1}))
    assert (masked[:, 0] > 0).sum() < 30
    assert run(eff(red, {**blue, "enabled": False}))[0] == pytest.approx([1, 0, 0])


def test_effect_brightness_and_empty():
    assert run(eff({"generator": "gradient", "colors": ["#ffffff"]}, brightness=0.25)).max() == pytest.approx(0.25)
    assert run(Effect(name="aus")).max() == 0


def test_no_jump_when_speed_changes():
    """Tempo ändern (Editor) darf das Muster nicht springen lassen."""
    e1 = eff({"generator": "gradient", "colors": ["#ff0000", "#0000ff"], "wrap": True, "speed": 1})
    c1 = CompiledEffect(e1)
    for _ in range(37):
        c1.advance(0.02)
    before = c1.render(U)
    e2 = eff({"generator": "gradient", "colors": ["#ff0000", "#0000ff"], "wrap": True, "speed": 0.1})
    c2 = CompiledEffect(e2, c1)
    assert np.allclose(c2.render(U), before)


# ---------- Modulation & Takt ----------

def test_trigger_envelope_peaks_and_decays():
    e = eff({"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
             "mods": [{"param": "opacity", "source": "beat", "amount": 1, "attack": 0, "release": 0.5}]})
    c = CompiledEffect(e)
    vals = []
    for trig in [False, True, False, False, False]:
        c.advance(0.1, ModContext(triggers=frozenset({"beat"} if trig else set())))
        vals.append(float(c.render(U)[0, 0]))
    assert vals[0] == 0 and vals[1] == pytest.approx(1)
    assert vals[1] > vals[2] > vals[3] > vals[4] > 0


def test_level_follower_and_negative_amount():
    e = eff({"generator": "gradient", "colors": ["#ffffff"],
             "mods": [{"param": "opacity", "source": "bass", "amount": -1, "attack": 0, "release": 0}]})
    loud = ModContext(levels={"bass": 1.0, "mid": 0, "high": 0, "volume": 0})
    assert run(e, ctx=loud).max() == 0


def test_effect_level_modulation():
    e = eff({"generator": "gradient", "colors": ["#ffffff"]}, brightness=0,
            mods=[{"param": "brightness", "source": "fader1", "amount": 1, "attack": 0, "release": 0}])
    assert run(e, ctx=ModContext(faders=(0.5, 0, 0, 0))).max() == pytest.approx(0.5)


def test_lfo_synced_to_beat():
    e = eff({"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
             "mods": [{"param": "opacity", "source": "lfo", "sync": "1", "shape": "saw", "amount": 1,
                       "attack": 0, "release": 0}]})
    c = CompiledEffect(e)
    c.advance(0.02, ModContext(beat_pos=2.0))  # halber Takt
    assert c.render(U)[0, 0] == pytest.approx(0.5)


def test_release_in_beats_follows_tempo():
    """Abklingen 2 Beats: bei 120 BPM eine Sekunde, bei 60 BPM zwei Sekunden."""
    def after(seconds, bpm):
        e = eff({"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
                 "mods": [{"param": "opacity", "source": "beat", "amount": 1, "attack": 0,
                           "release": 2, "release_unit": "beats"}]})
        c = CompiledEffect(e)
        c.advance(0.01, ModContext(triggers=frozenset({"beat"}), bpm=bpm))
        steps = round(seconds / 0.01)
        for _ in range(steps):
            c.advance(0.01, ModContext(bpm=bpm))
        return float(c.render(U)[0, 0])
    # Nach der Abklingzeit sind ca. 95 % weg (exp(-3) ≈ 0,05)
    assert after(1.0, 120) == pytest.approx(np.exp(-3), abs=0.02)
    assert after(1.0, 60) == pytest.approx(np.exp(-1.5), abs=0.03)
    assert after(2.0, 60) == pytest.approx(np.exp(-3), abs=0.02)


def test_custom_band_as_source_and_missing_band_is_zero():
    e = eff({"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
             "mods": [{"param": "opacity", "source": "sub", "amount": 1, "attack": 0, "release": 0}]})
    assert run(e, ctx=ModContext(levels={"sub": 1.0, "volume": 0})).max() == pytest.approx(1)
    assert run(e, ctx=ModContext(levels={"bass": 1.0, "volume": 0})).max() == 0   # Band fehlt: 0
    with pytest.raises(EffectError):
        validate_effect({"name": "x", "layers": [{"generator": "wave", "mods": [{"param": "opacity", "source": "Sub Bass"}]}]})


def test_prompt_lists_bands_and_roles():
    from lichtsteuerung.models import AudioSettings
    s = Settings(audio=AudioSettings(vocal_bands=["mid", "high"]))
    t = build_prompt("Vocal-Glow", None, [], [], s)
    assert "`vocal`: Vocal (Mitten, Höhen)" in t and "`bass`: Pegel Bass (30 Hz–150 Hz)" in t
    e = eff({"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
             "mods": [{"param": "opacity", "source": "vocal", "amount": 1, "attack": 0, "release": 0}]})
    assert run(e, ctx=ModContext(levels={"vocal": 1.0, "volume": 0})).max() == pytest.approx(1)


def test_new_sync_lengths():
    c = CompiledEffect(eff({"generator": "chase", "sync": "16", "speed": 1}))
    c.advance(0.02, ModContext(beat_pos=32.0))   # 8 von 16 Takten
    assert c.gens[0].phase == pytest.approx(0.5)


def test_layer_sync_follows_beat_position():
    c = CompiledEffect(eff({"generator": "chase", "sync": "1", "speed": 1}))
    c.advance(0.02, ModContext(beat_pos=1.0))
    assert c.gens[0].phase == pytest.approx(0.25)
    c.advance(0.02, ModContext(beat_pos=6.0))
    assert c.gens[0].phase == pytest.approx(1.5)


# ---------- Beispiele & Bibliothek ----------

def test_builtin_effects_valid_and_render():
    effects = builtin_effects()
    assert {"glut", "aus", "glut-drop-blitz", "beat-lauflicht"} <= set(effects)
    for e in effects.values():
        c = CompiledEffect(e)
        for trig in (frozenset(), frozenset({"beat", "bar", "drop"})):
            c.advance(0.02, ModContext(triggers=trig, beat_pos=3.3))
            out = c.render(U, 1)
            assert out.shape == (144, 3) and 0 <= out.min() and out.max() <= 1


def test_library_first_start_save_delete(tmp_path):
    store = DataStore(tmp_path / "d")
    lib = EffectLibrary(store)
    assert len(lib.list()) == len(builtin_effects())
    key = lib.save(lib.get("glut").model_copy(update={"name": "Glut (Kopie)"}))
    assert key == "glut-kopie"
    assert EffectLibrary(store).get(key).name == "Glut (Kopie)"
    lib.delete(key)
    assert not (store.path / "effects" / f"{key}.json").exists()
    if store.git_enabled:
        store.sync()
        log = subprocess.run(["git", "log", "--format=%B"], cwd=store.path, capture_output=True,
                             encoding="utf-8").stdout
        assert "Effekt Glut (Kopie) angelegt" in log and "gelöscht" in log
    # Gelöschte Beispiele kommen nicht wieder
    lib.delete("aus")
    assert not EffectLibrary(store).exists("aus")


def test_library_reports_broken_file(tmp_path):
    store = DataStore(tmp_path / "d", use_git=False)
    EffectLibrary(store)
    (store.path / "effects" / "kaputt.json").write_text('{"name": "x", "layers": [{"generator": "laser"}]}')
    lib = EffectLibrary(store)
    assert "kaputt" in lib.errors and not lib.exists("kaputt")


# ---------- Geometrie ----------

def test_line_layout_rotated():
    d = Device(id="a", host="x", pixel_count=144, type="roehre",
               geometry={"shape": "line", "position": [2, 1, 2.4], "rotation": [0, 0, 90]})
    w = world_positions(d, Settings())
    assert w[0] == pytest.approx([2, 0.5, 2.4]) and w[-1] == pytest.approx([2, 1.5, 2.4])


def test_matrix_serpentine_rows_top_to_bottom():
    d = Device(id="m", host="x", pixel_count=12,
               geometry={"shape": "matrix", "width": 4, "height": 3, "serpentine": True, "spacing_m": 0.1})
    pos, u = local_layout(d)
    assert pos[3][0] == pytest.approx(pos[4][0])  # Zickzack: Zeilenwechsel auf derselben Seite
    assert pos[0][2] > pos[11][2]                  # Zeile 0 oben
    assert list(u[:4]) == [0, 0, 0, 0] and u[-1] == 1


def test_cylinder_layout():
    d = Device(id="p", host="x", pixel_count=50,
               geometry={"shape": "cylinder", "radius_m": 0.2, "height_m": 0.4, "turns": 5})
    pos, u = local_layout(d)
    assert np.allclose(np.hypot(pos[:, 0], pos[:, 1]), 0.2)
    assert pos[0][2] == pytest.approx(0.2) and pos[-1][2] == pytest.approx(-0.2)


# ---------- KI-Prompt ----------

def test_prompt_contains_format_examples_devices_wish():
    current = builtin_effects()["glut"]
    dev = Device(id="adegan-101", host="x", pixel_count=144, type="roehre")
    text = build_prompt("mehr Orange bitte", current, [builtin_effects()["beat-lauflicht"]], [dev], Settings())
    assert "## Generator `noise`" in text and "Mischmodi" in text
    assert '"generator": "chase"' in text and "adegan-101: Röhre, 144 Pixel" in text
    assert "# Aktueller Effekt" in text and text.rstrip().endswith("mehr Orange bitte")
    # Das Beispiel im Prompt ist selbst gültig
    block = text.split("# Beispiele")[1].split("# Geräte im Raum")[0]
    validate_effect(json.loads(block))


def test_schema_doc_is_up_to_date():
    """docs/effekt-schema.md muss zum Datenmodell passen: python -m lichtsteuerung schema-doc > docs/effekt-schema.md"""
    from pathlib import Path

    from lichtsteuerung.__main__ import schema_doc_text
    doc = Path(__file__).parent.parent / "docs" / "effekt-schema.md"
    assert doc.read_text(encoding="utf-8") == schema_doc_text()


def test_release_capped_at_11_and_old_files_still_load():
    from lichtsteuerung.effects.model import Modulation
    assert Modulation.model_json_schema()["properties"]["release"]["maximum"] == 11
    assert Modulation(param="opacity", source="bass", release=20).release == 11   # alte Datei mit 20 s
    assert Modulation(param="opacity", source="bass", release=0.35).release == 0.35


# ---------- Ordner, Reihenfolge, Schlagwörter ----------

def test_folder_tree_normalize_and_place():
    from lichtsteuerung.effects.folders import Layout, folder_paths, normalize, place
    raw = {"items": ["a", {"id": "f1", "name": "Drops", "items": ["b", "weg", {"id": "f2", "name": "Hart", "items": ["c", "a"]}]},
                     {"id": "f1", "name": "Doppelte ID", "items": []}]}
    n = normalize(Layout.model_validate(raw), {"a": "A", "b": "B", "c": "C", "e": "E", "d": "D"})
    d = n.model_dump()
    assert d["items"][0] == "a" and d["items"][-2:] == ["d", "e"]          # fehlende hinten, nach Name
    assert d["items"][1]["items"] == ["b", {"id": "f2", "name": "Hart", "items": ["c"]}]   # „weg“ und doppeltes a raus
    assert d["items"][2]["id"] != "f1"                                      # doppelte Ordner-ID neu vergeben
    assert folder_paths(n)["f2"] == "Drops / Hart"
    moved = place(n, "e", "f2", after="c").model_dump()
    assert moved["items"][1]["items"][1]["items"] == ["c", "e"] and "e" not in moved["items"]


def test_tags_are_cleaned_and_limited():
    e = Effect.model_validate({"name": "x", "tags": [" Drop ", "drop", "", "ruhig  und   warm"]})
    assert e.tags == ["Drop", "ruhig und warm"]
    with pytest.raises(ValueError, match="zu lang"):
        Effect.model_validate({"name": "x", "tags": ["x" * 25]})
    assert "tags" not in compact(Effect(name="x"))   # leer = nicht im Prompt-Beispiel
