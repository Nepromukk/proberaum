"""Effekt-Presets: nur die Abweichungen speichern, in Szenen pro Eintrag auswählen."""

import pytest

from lichtsteuerung.effects.presets import PresetError, apply, diff
from lichtsteuerung.effects.validate import validate_effect

from test_integration import add_sims, setup, wait_for  # noqa: F401  (Fixture)

BASE = {"name": "Testlicht", "speed": 1.0, "layers": [
    {"generator": "gradient", "colors": ["#ff0000"]},
    {"generator": "twinkle", "blend": "add", "opacity": 0.0}]}


def eff(data):
    return validate_effect(data)[0]


def with_layer(i, **kw):
    d = {**BASE, "layers": [dict(x) for x in BASE["layers"]]}
    d["layers"][i].update(kw)
    return d


def test_diff_and_apply():
    base = eff(BASE)
    variant = eff({**with_layer(0, colors=["#0000ff"]), "speed": 2.0, "name": "egal"})
    changes = diff(base, variant)
    assert changes == {"speed": 2.0, "layers": {"0": {"generator": "gradient", "colors": ["#0000ff"]}}}
    assert apply(base, changes, "Blau").name == "Testlicht – Blau"
    # Effekt ändert sich: Werte ohne Abweichung im Preset kommen vom Effekt
    base2 = eff(with_layer(1, opacity=0.5))
    out = apply(base2, changes)
    assert out.layers[1].opacity == 0.5 and out.layers[0].colors == ["#0000ff"] and out.speed == 2.0
    # Aufbau geändert: Konflikt
    with pytest.raises(PresetError, match="gibt es im Effekt nicht mehr"):
        apply(eff({**BASE, "layers": BASE["layers"][1:]}), {"layers": {"1": {"generator": "twinkle", "opacity": 1}}})
    with pytest.raises(PresetError, match="andere Art"):
        apply(eff({**BASE, "layers": [{"generator": "wave"}, BASE["layers"][1]]}), changes)
    with pytest.raises(PresetError, match="Ebenen hinzufügen"):
        diff(base, eff({**BASE, "layers": BASE["layers"][:1]}))
    with pytest.raises(PresetError, match="Art einer Ebene"):
        diff(base, eff({**BASE, "layers": [BASE["layers"][0], {"generator": "noise"}]}))


def blue(sim):
    return sim.frame[2] > 0 and sim.frame[0] == 0


def red(sim):
    return sim.frame[0] > 0 and sim.frame[2] == 0


def test_presets_in_scenes_end_to_end(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    key = client.post("/api/effects", json={"effect": BASE}).json["id"]
    # Preset aus einem bearbeiteten Effekt
    r = client.post(f"/api/effects/{key}/presets", json={"name": "Blau", "effect": with_layer(0, colors=["#0000ff"])})
    assert r.status_code == 201, r.json
    pid = r.json["id"]
    assert r.json["changes"] == {"layers": {"0": {"generator": "gradient", "colors": ["#0000ff"]}}}
    assert client.post(f"/api/effects/{key}/presets", json={"name": "blau", "effect": BASE}).status_code == 400   # Name doppelt
    assert client.post(f"/api/effects/{key}/presets", json={"name": "Gleich", "effect": BASE}).status_code == 400  # keine Abweichung
    fx = next(e for e in client.get("/api/effects").json["effects"] if e["id"] == key)
    assert fx["presets"] == [{"id": pid, "name": "Blau", "error": None}]
    # Szene: 101 mit Preset, 102 ohne
    scene = {"name": "Presets", "fade_s": 0, "entries": [
        {"target": "adegan-101", "effect": key, "preset": pid}, {"target": "adegan-102", "effect": key}]}
    assert client.post("/api/scenes", json={"scene": {**scene, "entries": [
        {"target": "*", "effect": key, "preset": "gibt-es-nicht"}]}}).status_code == 400
    sid = client.post("/api/scenes", json={"scene": scene}).json["id"]
    saved = next(s for s in client.get("/api/scenes").json["scenes"] if s["id"] == sid)
    assert saved["entries"] == scene["entries"]
    client.post(f"/api/scenes/{sid}/activate", json={"fade": 0})
    assert wait_for(lambda: blue(sims[0]) and red(sims[1]))
    # Effekt ändern (Gradient grün): 102 wird grün, 101 bleibt blau (Preset legt die Farbe fest)
    r = client.put(f"/api/effects/{key}", json={"effect": with_layer(0, colors=["#00ff00"])})
    assert r.status_code == 200 and r.json["warnings"] == []
    assert wait_for(lambda: sims[1].frame[1] > 0 and sims[1].frame[0] == 0 and blue(sims[0]))
    # Preset überschreiben: jetzt Tempo statt Farbe → 101 wird grün wie der Effekt
    r = client.put(f"/api/effects/{key}/presets/{pid}", json={"effect": {**with_layer(0, colors=["#00ff00"]), "speed": 3}})
    assert r.status_code == 200 and r.json["changes"] == {"speed": 3.0} and r.json["name"] == "Blau"
    assert wait_for(lambda: sims[0].frame[1] > 0 and sims[0].frame[2] == 0)
    # Aktuelle Zuweisungen übernehmen: Preset bleibt dabei
    client.post("/api/action/effect.assign", json={"target": "adegan-102", "effect": key, "preset": pid})
    entries = client.post("/api/scenes/capture").json["scene"]["entries"]
    assert {"target": "adegan-102", "effect": key, "preset": pid} in entries
    # Konflikt: Effekt verliert die Ebene, auf die sich ein Preset bezieht
    client.put(f"/api/effects/{key}/presets/{pid}", json={"effect": with_layer(1, opacity=0.7)})
    r = client.put(f"/api/effects/{key}", json={"effect": {**BASE, "layers": BASE["layers"][:1]}})
    assert any("passt nicht mehr" in w for w in r.json["warnings"])
    assert next(e for e in client.get("/api/effects").json["effects"] if e["id"] == key)["presets"][0]["error"]
    r = client.post(f"/api/scenes/{sid}/activate", json={"fade": 0})
    assert any("ohne Preset" in w for w in r.json["warnings"])
    # Preset löschen: Szene, die es nutzt, wird genannt
    r = client.delete(f"/api/effects/{key}/presets/{pid}")
    assert r.status_code == 200 and any("Presets" in w for w in r.json["warnings"])
    assert client.get(f"/api/effects/{key}/presets/{pid}").status_code == 404
    # Effekt löschen nimmt die Presets mit
    client.post(f"/api/effects/{key}/presets", json={"name": "Hell", "effect": {**BASE, "layers": BASE["layers"][:1], "brightness": 0.5}})
    assert (core.store.path / "presets" / f"{key}.json").exists()
    client.delete(f"/api/scenes/{sid}")
    client.delete(f"/api/effects/{key}")
    assert not (core.store.path / "presets" / f"{key}.json").exists()
