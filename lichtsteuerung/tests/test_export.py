"""Effekte exportieren (auch vom Handy aus): ein Effekt als JSON, Ordner/alle/Auswahl als ZIP, mit Presets."""

import io
import json
import zipfile

import pytest

from lichtsteuerung.app import create_app
from lichtsteuerung.core import Core


def fx(name, color="#400080"):
    return {"name": name, "layers": [{"generator": "gradient", "colors": [color, "#000000"]}]}


@pytest.fixture
def env(tmp_path):
    core = Core(tmp_path / "daten", use_git=False)
    app, _ = create_app(core)
    return core, app.test_client()


def remote(c, url):
    """Wie ein Handy im WLAN: andere Adresse als der Rechner selbst."""
    return c.get(url, environ_base={"REMOTE_ADDR": "192.168.1.50"})


def zip_of(r):
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.mimetype == "application/zip"
    return zipfile.ZipFile(io.BytesIO(r.data))


def test_single_effect_with_presets(env):
    core, c = env
    key, _ = core.save_effect(fx("Schattenklinge"))
    variant = {**fx("Schattenklinge"), "brightness": 0.4}
    core.save_preset(key, {"name": "Leise", "effect": variant})
    r = remote(c, f"/api/effects/{key}/export")
    assert r.status_code == 200
    assert f'filename="{key}.json"' in r.headers["Content-Disposition"]
    data = json.loads(r.data)
    assert data["name"] == "Schattenklinge" and data["layers"][0]["generator"] == "gradient"
    assert data["presets"] == {"leise": {"name": "Leise", "changes": {"brightness": 0.4}}}
    assert remote(c, "/api/effects/gibts-nicht/export").status_code == 404


def test_zip_all_folder_and_selection(env):
    core, c = env
    a, _ = core.save_effect(fx("Monolith"))
    b, _ = core.save_effect(fx("Pendel"))
    d, _ = core.save_effect(fx("Glut"))
    tree = core.effect_folders().model_dump(mode="json")
    tree["items"] = [x for x in tree["items"] if x not in (a, b)]
    tree["items"].append({"id": "dnb1", "name": "DnB: Favoriten", "items": [a, {"id": "sub1", "name": "Ruhig", "items": [b]}]})
    core.set_effect_folders(tree)

    z = zip_of(remote(c, "/api/effect-export"))
    names = set(z.namelist())
    assert f"{d}.json" in names
    assert f"DnB- Favoriten/{a}.json" in names and f"DnB- Favoriten/Ruhig/{b}.json" in names
    assert len(names) == len(core.effects.items())

    r = remote(c, "/api/effect-export?folder=dnb1")
    assert sorted(zip_of(r).namelist()) == sorted([f"DnB- Favoriten/{a}.json", f"DnB- Favoriten/Ruhig/{b}.json"])
    assert "effekte-dnb-favoriten-" in r.headers["Content-Disposition"]

    z = zip_of(remote(c, f"/api/effect-export?ids={a},{d}"))
    assert sorted(z.namelist()) == sorted([f"DnB- Favoriten/{a}.json", f"{d}.json"])

    assert remote(c, "/api/effect-export?folder=weg").status_code == 400
    assert remote(c, "/api/effect-export?ids=gibts-nicht").status_code == 400


def test_export_needs_pin_from_other_devices(env):
    core, c = env
    key, _ = core.save_effect(fx("Glut"))
    core.access.set_pin("1234")
    assert remote(c, f"/api/effects/{key}/export").status_code == 401
    assert remote(c, "/api/effect-export").status_code == 401
    assert c.get(f"/api/effects/{key}/export").status_code == 200   # am Rechner selbst ohne PIN


def test_export_import_round_trip_keeps_presets(env, tmp_path):
    core, c = env
    a, _ = core.save_effect(fx("Monolith"))
    core.save_preset(a, {"name": "Dunkel", "effect": {**fx("Monolith"), "brightness": 0.3}})
    core.save_preset(a, {"name": "Schnell", "effect": {**fx("Monolith"), "speed": 2}})
    b, _ = core.save_effect(fx("Pendel"))
    raw = remote(c, f"/api/effect-export?ids={a},{b}").data

    other = Core(tmp_path / "anderer-rechner", use_git=False)
    app2, _ = create_app(other)
    c2 = app2.test_client()
    r = c2.post("/api/import/check", data={"files": [(io.BytesIO(raw), "effekte.zip")]},
                content_type="multipart/form-data")
    items = {i["name"]: i for i in r.json["items"]}
    assert items["Monolith"]["presets"] == 2 and items["Monolith"]["warnings"] == []
    r = c2.post("/api/import", data={"files": [(io.BytesIO(raw), "effekte.zip")]},
                content_type="multipart/form-data")
    assert [x["status"] for x in r.json["results"]] == ["new", "new"]
    key = next(x["id"] for x in r.json["results"] if x["name"] == "Monolith")
    presets = other.presets.of(key)
    assert {p.name: p.changes for p in presets.values()} == {"Dunkel": {"brightness": 0.3}, "Schnell": {"speed": 2.0}}
    assert [p["name"] for p in other.preset_list(key)] == ["Dunkel", "Schnell"]


def test_import_drops_presets_that_do_not_fit(env):
    core, c = env
    data = {**fx("Nebel"), "presets": {
        "gut": {"name": "Gut", "changes": {"brightness": 0.5}},
        "kaputt": {"name": "Kaputt", "changes": {"layers": {"3": {"generator": "gradient"}}}},
        "unlesbar": {"changes": {}}}}
    r = c.post("/api/import", data={"files": [(io.BytesIO(json.dumps(data).encode()), "nebel.json")]},
               content_type="multipart/form-data")
    res = r.json["results"][0]
    assert res["status"] == "new" and res["presets"] == 1
    assert any("Kaputt" in w and "passt nicht" in w for w in res["warnings"])
    assert any("unlesbar" in w for w in res["warnings"])
    assert [p.name for p in core.presets.of(res["id"]).values()] == ["Gut"]
