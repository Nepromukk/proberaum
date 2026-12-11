"""Playlists: Spieler-Logik (ohne Audio/Engine) und API."""

import pytest

from test_integration import setup  # noqa: F401  (Fixture)

from lichtsteuerung.effects.model import Effect
from lichtsteuerung.playlists import PlaylistPlayer, overlay, parse


def _fx(name, layers=1):
    return Effect.model_validate({"name": name, "layers": [{"generator": "gradient", "colors": ["#ff0000"]}] * layers})


class Rig:
    def __init__(self):
        self.applied = []
        self.player = PlaylistPlayer(lambda a, fade, drive=None: self.applied.append(({k: (s, e.name) for k, (s, e) in a.items()}, fade, drive)),
                                     lambda eid, preset: _fx(eid + (f"/{preset}" if preset else ""), 2 if eid == "basis" else 1),
                                     lambda: 120.0)

    def last(self):
        assign, fade, _ = self.applied[-1]
        return next(iter(assign.values())), fade


PL = {
    "name": "Set", "entries": [
        {"effect": "basis", "transition": {"fade": 2, "unit": "beats"},
         "cues": {"drop": {"action": "switch", "effect": "strobo"},
                  "breakdown": {"action": "layer", "effect": "nebel", "blend": "add", "transition": {"fade": 1, "unit": "bars"}}},
         "advance": "bars", "advance_bars": 8},
        {"effect": "zwei", "target": "group:decke", "advance": "drop"},
        {"effect": "drei", "name": "Outro"},
    ],
}


def test_player_cues_and_advance():
    r = Rig()
    pl = parse(PL)
    r.player.start("set", pl, 0, bar=10.0, section="normal")
    (spec, name), fade = r.last()
    assert spec == {"effect": "basis"} and fade == pytest.approx(1.0)   # 2 Beats bei 120 BPM
    # Drop: Wechsel, hart
    assert r.player.tick(11.0, "drop")
    (spec, name), fade = r.last()
    assert spec["effect"] == "strobo" and fade == 0
    # Drop vorbei: zurück zum Grund-Effekt
    assert r.player.tick(12.0, "normal")
    assert r.last()[0][0] == {"effect": "basis"}
    assert not r.player.tick(12.5, "normal")
    # Breakdown: Ebene drauf, 1 Takt = 2 s
    r.player.tick(13.0, "breakdown")
    (spec, name), fade = r.last()
    assert spec == {"effect": "basis", "layer": "nebel"} and name == "basis + nebel" and fade == pytest.approx(2.0)
    # Nach 8 Takten weiter zu Eintrag 2 (Ziel Gruppe)
    r.player.tick(18.0, "normal")
    assert r.player.index == 1 and "group:decke" in r.applied[-1][0]
    # Eintrag 2: weiter beim nächsten Drop
    r.player.tick(19.0, "buildup")
    assert r.player.index == 1
    r.player.tick(20.0, "drop")
    assert r.player.index == 2 and r.player.status()["entry"] == "Outro"
    # Ende ohne Schleife: bleibt stehen
    r.player.next(21.0)
    assert r.player.index == 2 and r.player.status()["ended"]
    r.player.prev(22.0)
    assert r.player.index == 1
    r.player.stop()
    assert r.player.status() is None and not r.player.tick(23.0, "drop")


def test_player_starts_inside_section_and_loops():
    r = Rig()
    pl = parse({**PL, "loop": True})
    r.player.start("set", pl, 0, bar=0.0, section="drop")
    assert r.last()[0][0]["effect"] == "strobo"          # mitten im Drop gestartet: Regel gilt sofort
    r.player.goto(2, 1.0)
    r.player.next(2.0)
    assert r.player.index == 0                            # Schleife


def test_overlay_limits_layers():
    eff, cut = overlay(_fx("a", 6), _fx("b", 3), "add")
    assert len(eff.layers) == 8 and cut and eff.layers[6].blend == "add"


def test_playlist_validation():
    with pytest.raises(ValueError):
        parse({"name": "Leer", "entries": []})
    with pytest.raises(ValueError):
        parse({"name": "X", "entries": [{"effect": "a", "cues": {"intro": {"effect": "b"}}}]})


def test_playlist_api_and_actions(setup):
    core, c, _ = setup
    body = {"name": "Abend", "entries": [
        {"effect": "glut", "cues": {"drop": {"effect": "strobo"}}},
        {"effect": "feuer", "name": "Track 2"}]}
    r = c.post("/api/playlists", json={"playlist": body})
    assert r.status_code == 201
    pid = r.json["id"]
    assert c.post("/api/playlists", json={"playlist": {**body, "entries": [{"effect": "gibtsnicht"}]}}).status_code == 400
    panel = c.get("/api/live/panel").json["playlists"]
    assert panel[0]["entries"] == ["Glut", "Track 2"]
    # Ohne PIN als Live-Aktion steuerbar
    assert c.post("/api/action/playlist.start", json={"playlist": pid}).status_code == 200
    core.engine.sync()
    assert core.engine.runtime_state()["assignments"]["*"]["effect"] == "glut"
    st = core.live()["playlist"]
    assert st["name"] == "Abend" and st["index"] == 0 and st["next"] == "Track 2"
    assert c.post("/api/action/playlist.next").status_code == 200
    core.engine.sync()
    assert core.engine.runtime_state()["assignments"]["*"]["effect"] == "feuer"
    # Szene von Hand beendet die Playlist
    c.post("/api/scenes/aus/activate", json={"fade": 0})
    assert core.live()["playlist"] is None
    assert c.post("/api/action/playlist.next").status_code == 400
    assert c.delete(f"/api/playlists/{pid}").status_code == 204


def test_transition_waits_for_band_and_drive():
    r = Rig()
    pl = parse({"name": "B", "entries": [
        {"effect": "eins"},
        {"effect": "zwei", "transition": {"fade": 4, "unit": "beats", "drive": "bass",
                                          "wait_band": "sub", "wait_level": 0.7, "wait_max_bars": 2}},
        {"effect": "drei", "transition": {"fade": 1, "unit": "bars", "wait_band": "sub", "wait_level": 0.7, "wait_max_bars": 2}},
    ]})
    r.player.start("b", pl, 0, bar=0.0, section="normal")
    n = len(r.applied)
    r.player.next(1.0)
    assert r.player.index == 1 and len(r.applied) == n and r.player.status()["waiting"] == "sub"
    assert not r.player.tick(1.5, "normal", {"sub": 0.4})            # zu leise: wartet weiter
    assert r.player.tick(1.6, "normal", {"sub": 0.8})                # Schwelle erreicht: jetzt
    assign, fade, drive = r.applied[-1]
    assert next(iter(assign.values()))[0] == {"effect": "zwei"} and fade == pytest.approx(2.0) and drive == "bass"
    assert r.player.status()["waiting"] is None
    # Spätestens nach wait_max_bars
    r.player.next(5.0)
    assert not r.player.tick(6.0, "normal", {"sub": 0.0})
    assert r.player.tick(7.0, "normal", {"sub": 0.0})
    assert next(iter(r.applied[-1][0].values()))[0] == {"effect": "drei"}


def test_engine_fade_rate():
    from lichtsteuerung.engine import fade_rate
    assert fade_rate(0) == pytest.approx(0.15) and fade_rate(1) == pytest.approx(2.0)
    assert 0.9 < fade_rate(0.5) < 1.2 and fade_rate(5) == fade_rate(1)


def test_playlist_rejects_unknown_band(setup):
    core, c, _ = setup
    body = {"name": "X", "entries": [{"effect": "glut", "transition": {"drive": "gibtsnicht"}}]}
    r = c.post("/api/playlists", json={"playlist": body})
    assert r.status_code == 400 and "gibtsnicht" in r.json["error"]
    body["entries"][0]["transition"] = {"drive": "bass", "wait_band": "hihat"}   # Band und Rolle gehen
    assert c.post("/api/playlists", json={"playlist": body}).status_code == 201


def test_ai_playlist_prompt_import_accept(setup):
    import json as _json
    from lichtsteuerung.playlist_prompt import EXAMPLE
    core, c, _ = setup
    text = c.post("/api/playlists/prompt", json={"wish": "4 Einträge Neurofunk"}).json["text"]
    assert "4 Einträge Neurofunk" in text and "`glut`" in text and "drive" in text and "Beispiel-Antwort" in text
    # Das Beispiel aus dem Prompt muss selbst durchgehen
    prev = c.post("/api/playlists/import", json={"text": "```json\n" + _json.dumps(EXAMPLE) + "\n```"}).json
    assert prev["playlist"]["name"] == "Dungeon-Abend" and prev["effects"][0]["key"] == "neu-blitzfeuer"
    assert not [w for w in prev["warnings"] if "gibt es nicht" in w], prev["warnings"]
    # Unbekanntes wird repariert statt abgelehnt
    bad = {"playlist": {"name": "Wild", "entries": [
        {"effect": "gibtsnicht"},
        {"effect": "glut", "preset": "falsch", "transition": {"drive": "quatsch"},
         "cues": {"intro": {"effect": "glut"}, "drop": {"action": "switch", "effect": "auchnicht"}}}]}}
    prev2 = c.post("/api/playlists/import", json={"text": "Hier: " + _json.dumps(bad)}).json
    assert len(prev2["playlist"]["entries"]) == 1 and prev2["playlist"]["entries"][0]["cues"] == {}
    assert "preset" not in prev2["playlist"]["entries"][0] and len(prev2["warnings"]) >= 4
    assert c.post("/api/playlists/import", json={"text": "kein json"}).status_code == 400
    # Übernehmen: neuer Effekt in eigenem Ordner, Verweis umgeschrieben
    r = c.post("/api/playlists/accept", json={"playlist": prev["playlist"], "effects": prev["effects"]})
    assert r.status_code == 201, r.json
    new_id = r.json["effects"][0]
    assert core.effects.exists(new_id)
    pl = core.playlists.get(r.json["id"])
    assert pl.entries[0].cues["drop"].effect == new_id
    folders = [it for it in core.effect_folders().items if not isinstance(it, str)]
    assert any(f.name == "KI · Dungeon-Abend" and new_id in f.items for f in folders)


def test_ai_playlist_prompt_only_selected_effects(setup):
    _, c, _ = setup
    full = c.post("/api/playlists/prompt", json={"wish": "x"}).json["text"]
    assert "`glut`" in full and "`nebel`" in full and "Ausgewählt:" not in full
    text = c.post("/api/playlists/prompt", json={"wish": "x", "effects": ["glut", "gibtsnicht"]}).json["text"]
    lib = text.split("# Effekte in der Bibliothek")[1].split("# Geräte")[0]
    assert "`glut`" in lib and "`nebel`" not in lib and "Ausgewählt: 1 von" in lib
    none = c.post("/api/playlists/prompt", json={"wish": "x", "effects": []}).json["text"]
    assert "nur neue Effekte" in none
    assert c.post("/api/playlists/prompt", json={"effects": "glut"}).status_code == 400
