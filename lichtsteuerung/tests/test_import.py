"""Mehrfach-Import: mehrere Dateien, Listen, Sammlungen und ZIP, Art automatisch, Namensgleichheit."""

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


def upload(c, url, files, choices=None):
    data = {"files": [(io.BytesIO(raw if isinstance(raw, bytes) else json.dumps(raw).encode()), name)
                      for name, raw in files]}
    if choices is not None:
        data["choices"] = json.dumps(choices)
    r = c.post(url, data=data, content_type="multipart/form-data")
    assert r.status_code == 200, r.json
    return r.json


def test_several_files_list_and_zip_are_recognized(env):
    core, c = env
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("sammlung/glut.json", json.dumps(fx("Glut Test", "#800000")))
        z.writestr("sammlung/profil.json", json.dumps({"name": "Mein Profil",
                                                       "audio": core.settings.audio.model_dump(mode="json")}))
        z.writestr("__MACOSX/._glut.json", b"x")
        z.writestr("liesmich.pdf", b"%PDF")
    playlist = {"name": "Import-Liste", "loop": True, "entries": [{"effect": "nebel-test", "target": "*"}]}
    files = [("nebel-test.json", fx("Nebel Test")),
             ("liste.json", [fx("Liste A"), fx("Liste B")]),
             ("ki-antwort.txt", ("Hier die Playlist:\n```json\n" + json.dumps(
                 {"playlist": {"name": "KI-Liste", "entries": [{"effect": "neu-1"}]},
                  "effects": [{"key": "neu-1", "effect": fx("KI Effekt")}]}) + "\n```").encode()),
             ("playlist.json", playlist),
             ("paket.zip", buf.getvalue()),
             ("kaputt.json", b"{nicht json")]
    items = upload(c, "/api/import/check", files)["items"]
    kinds = sorted((i["kind"] or "-", i["name"]) for i in items)
    assert kinds == [("-", ""), ("effect", "Glut Test"), ("effect", "KI Effekt"), ("effect", "Liste A"),
                     ("effect", "Liste B"), ("effect", "Nebel Test"), ("playlist", "Import-Liste"),
                     ("playlist", "KI-Liste"), ("profile", "Mein Profil")]
    assert all(i["error"] is None for i in items if i["kind"]), items
    assert not core.effects.exists("liste-a")    # Prüfen speichert nichts

    res = upload(c, "/api/import", files)
    assert [r["status"] for r in res["results"]].count("new") == 8
    assert res["folder"] and res["folder"].startswith("Import ")
    # Playlists zeigen auf die gespeicherten Effekte aus demselben Import
    pls = {p.name: p for p in core.playlists.items().values()}
    assert pls["Import-Liste"].entries[0].effect == "nebel-test"
    ki_fx = pls["KI-Liste"].entries[0].effect
    assert core.effects.get(ki_fx).name == "KI Effekt"
    assert any(p["name"] == "Mein Profil" for p in core.band_profiles.list())


def test_name_conflicts_copy_replace_skip(env):
    core, c = env
    core.save_effect(fx("Pendel"))
    core.save_effect(fx("Monolith"))
    core.save_effect(fx("Klinge"))
    files = [("a.json", fx("Pendel", "#000080")), ("b.json", fx("monolith ", "#000080")),
             ("c.json", fx("Klinge", "#000080")),
             ("liste.json", {"name": "Liste X", "loop": True, "entries": [{"effect": "c"}]})]
    items = {i["name"].strip(): i for i in upload(c, "/api/import/check", files)["items"]}
    assert items["Pendel"]["conflict"] == "pendel" and items["monolith"]["conflict"] == "monolith"
    choices = {str(items["monolith"]["n"]): "replace", str(items["Klinge"]["n"]): "skip"}
    res = {r["name"].strip(): r for r in upload(c, "/api/import", files, choices)["results"]}
    assert res["Pendel"]["status"] == "new" and res["Pendel"]["saved_name"] == "Pendel 2"
    assert core.effects.get(res["Pendel"]["id"]).layers[0].colors[0] == "#000080"
    assert res["monolith"]["status"] == "replaced" and res["monolith"]["id"] == "monolith"
    assert core.effects.get("monolith").layers[0].colors[0] == "#000080"
    assert res["Klinge"]["status"] == "skipped" and core.effects.get("klinge").layers[0].colors[0] == "#400080"
    # Übersprungener Effekt: die Playlist nimmt den vorhandenen gleichnamigen
    assert res["Liste X"]["status"] == "new"
    assert core.playlists.get(res["Liste X"]["id"]).entries[0].effect == "klinge"


def test_old_scene_files_are_named_and_skipped(env):
    """Sicherung von vor v0.54: Szenen gibt es nicht mehr, der Rest der Dateien kommt trotzdem."""
    core, c = env
    scene = {"version": 1, "name": "Party", "fade_s": 1.0, "color": "#ff7a30", "faders": [],
             "entries": [{"target": "*", "effect": "glut"}]}
    files = [("party.json", scene), ("alles.json", {"effects": [fx("Aus Sicherung")], "scenes": [scene]})]
    items = upload(c, "/api/import/check", files)["items"]
    assert [bool(i["error"]) for i in items] == [True, False, True]
    assert "„Party“ ist eine Szene" in items[0]["error"] and items[0]["kind"] is None
    results = upload(c, "/api/import", files)["results"]
    assert sorted(r["status"] for r in results) == ["failed", "failed", "new"]
    assert core.effects.exists("aus-sicherung")


def test_missing_effect_is_reported_and_rest_is_imported(env):
    core, c = env
    files = [("p.json", {"name": "Ohne Effekt", "entries": [{"effect": "gibt-es-nicht"}]}),
             ("e.json", fx("Einzeln"))]
    res = upload(c, "/api/import", files)["results"]
    bad = next(r for r in res if r["name"] == "Ohne Effekt")
    assert bad["status"] == "failed" and "gibt-es-nicht" in bad["error"]
    assert next(r for r in res if r["name"] == "Einzeln")["status"] == "new"
    assert core.effects.exists("einzeln")
