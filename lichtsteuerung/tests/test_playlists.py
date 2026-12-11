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


def test_variants_in_order_and_random():
    r = Rig()
    pl = parse({"name": "V", "loop": True, "entries": [
        {"effect": "a", "variants": [{"effect": "b"}, {"effect": "c", "preset": "p"}],
         "cues": {"drop": {"action": "switch", "effect": "d", "pick": "random",
                           "variants": [{"effect": "e"}, {"effect": "f"}]}}},
        {"effect": "z"}]})
    assert ("c", "p") in pl.effect_refs() and ("f", None) in pl.effect_refs()
    r.player.start("v", pl, 0, bar=0.0, section="normal")
    seen = [r.last()[0][0]]
    st = r.player.status()
    assert st["variant"] == {"n": 1, "of": 3} and st["effect"] == "a"
    for k in range(5):            # jeder Durchlauf der Schleife: nächste Variante
        r.player.next(1.0 + k)
        r.player.next(1.5 + k)
        seen.append(r.last()[0][0])
    assert seen == [{"effect": "a"}, {"effect": "b"}, {"effect": "c", "preset": "p"}, {"effect": "a"}, {"effect": "b"}, {"effect": "c", "preset": "p"}]
    # Drop per Zufall: nie zweimal hintereinander derselbe, alle kommen vor
    drops = []
    for k in range(40):
        r.player.tick(10.0 + k, "drop")
        drops.append(r.last()[0][0]["effect"])
        r.player.tick(10.5 + k, "normal")
    assert set(drops) == {"d", "e", "f"} and all(x != y for x, y in zip(drops, drops[1:]))
    # Nur ein Effekt: wie bisher
    assert r.player.status()["variant"] is not None
    r.player.next(60.0)
    assert r.player.status()["variant"] is None
    with pytest.raises(ValueError):
        parse({"name": "X", "entries": [{"effect": "a", "variants": [{"effect": "b"}] * 8}]})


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
    # Genre und Song-Aufbau: Unbekanntes fällt auf Vorlagen zurück
    song = {"playlist": {"name": "S", "genre": "techno", "detection": "bars", "structure": [{"kind": "chorus"}],
                         "entries": [{"effect": "glut", "advance": "song"}]}}
    prev3 = c.post("/api/playlists/import", json={"text": _json.dumps(song)}).json
    assert prev3["playlist"]["genre"] == "" and prev3["playlist"]["detection"] == "bars"
    assert prev3["playlist"]["structure"][0]["kind"] == "intro" and len(prev3["warnings"]) == 2
    assert "`structure`" in text and "`neurofunk`" in text
    # Übernehmen: neuer Effekt in eigenem Ordner, Verweis umgeschrieben
    r = c.post("/api/playlists/accept", json={"playlist": prev["playlist"], "effects": prev["effects"]})
    assert r.status_code == 201, r.json
    new_id = r.json["effects"][0]
    assert core.effects.exists(new_id)
    pl = core.playlists.get(r.json["id"])
    assert pl.entries[0].cues["drop"].effect == new_id
    assert pl.entries[1].cues["drop"].variants[0].effect == new_id and pl.entries[1].cues["drop"].pick == "random"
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


# ---------- Song-Aufbau nach Takten, Genre ----------

SONG = {
    "name": "Takte", "genre": "dubstep", "detection": "bars",
    "structure": [{"kind": "intro", "bars": 4}, {"kind": "buildup", "bars": 2}, {"kind": "drop", "bars": 4},
                  {"kind": "breakdown", "bars": 4, "on": False}, {"kind": "outro", "bars": 2}],
    "entries": [
        {"effect": "basis", "cues": {"drop": {"action": "switch", "effect": "strobo"},
                                     "buildup": {"action": "layer", "effect": "riser"},
                                     "breakdown": {"action": "switch", "effect": "nebel"}},
         "advance": "song"},
        {"effect": "zwei"},
    ],
}


def test_bars_detection_follows_structure_and_ignores_audio():
    r = Rig()
    pl = parse(SONG)
    assert pl.song_bars() == 12                       # Breakdown abgeschaltet
    r.player.start("t", pl, 0, bar=100.0, section="drop")
    assert r.last()[0][0] == {"effect": "basis"}      # Intro, Audio sagt "drop": zählt nicht
    st = r.player.status()["segment"]
    assert st["label"] == "Intro" and st["left"] == 4
    assert not r.player.tick(102.0, "drop")
    assert r.player.tick(104.0, "normal")             # Takt 5: Build-up
    assert r.last()[0][0] == {"effect": "basis", "layer": "riser"}
    r.player.tick(106.0, "breakdown")                 # Takt 7: Drop
    assert r.last()[0][0] == {"effect": "strobo"}
    r.player.tick(110.0, "normal")                    # Breakdown ist aus: gleich Outro
    assert r.last()[0][0] == {"effect": "basis"} and r.player.status()["segment"]["label"] == "Outro"
    r.player.tick(112.0, "normal")                    # 12 Takte: Song-Ende, weiter
    assert r.player.index == 1
    assert r.player.status()["segment"]["label"] == "Intro"   # neuer Eintrag zählt wieder ab Takt 1


def test_auto_detection_uses_audio_and_song_end_advance():
    r = Rig()
    pl = parse({**SONG, "detection": "auto"})
    r.player.start("t", pl, 0, bar=0.0, section="normal")
    r.player.tick(1.0, "drop")
    assert r.last()[0][0] == {"effect": "strobo"}     # Audio entscheidet
    r.player.tick(11.9, "normal")
    assert r.player.index == 0
    r.player.tick(12.0, "normal")
    assert r.player.index == 1                        # Song-Ende laut Aufbau


def test_restart_song_and_skip_segment():
    r = Rig()
    pl = parse(SONG)
    r.player.start("t", pl, 0, bar=0.0, section="normal")
    r.player.tick(3.0, "normal")
    r.player.skip_segment(3.0)                        # Intro sofort beenden
    r.player.tick(3.0, "normal")
    assert r.player.status()["segment"]["label"] == "Build-up"
    assert r.last()[0][0] == {"effect": "basis", "layer": "riser"}
    r.player.restart_song(3.5)                        # jetzt = Takt 1
    r.player.tick(3.5, "normal")
    assert r.player.status()["segment"]["label"] == "Intro" and r.player.index == 0


def test_genre_defaults_and_sorting(setup):
    from lichtsteuerung.playlists import GENRES, default_structure
    pl = parse({"name": "Alt", "entries": [{"effect": "a"}]})
    assert pl.genre == "" and pl.detection == "auto" and [s.kind for s in pl.structure] == [k for k, _ in GENRES[""][1]]
    assert [s.bars for s in default_structure("neurofunk")][:3] == [32, 16, 32]
    assert parse({"name": "N", "genre": "rock", "entries": [{"effect": "a"}]}).structure[1].kind == "strophe"
    with pytest.raises(ValueError):
        parse({"name": "X", "genre": "techno", "entries": [{"effect": "a"}]})
    core, c, _ = setup
    for name, genre in (("Zett", "rock"), ("Alpha", ""), ("Beta", "neurofunk"), ("Gamma", "rock")):
        assert c.post("/api/playlists", json={"playlist": {"name": name, "genre": genre,
                                                           "entries": [{"effect": "glut"}]}}).status_code == 201
    r = c.get("/api/playlists").json
    assert [p["name"] for p in r["playlists"]] == ["Beta", "Gamma", "Zett", "Alpha"]
    assert r["meta"]["genres"][0]["id"] == "neurofunk" and any(s["id"] == "refrain" for s in r["meta"]["segments"])
    panel = c.get("/api/live/panel").json["playlists"]
    assert panel[0]["genre_label"] == "Neurofunk / DnB"
    # Live-Aktionen ohne PIN
    pid = r["playlists"][0]["id"]
    assert c.post("/api/action/playlist.start", json={"playlist": pid}).status_code == 200
    assert c.post("/api/action/playlist.skip_segment").status_code == 200
    assert c.post("/api/action/playlist.restart_song").status_code == 200
    assert core.live()["playlist"]["segment"]["label"] == "Intro"


def test_origin_kind_tags(setup):
    import json as _json
    pl = parse({"name": "T", "tags": [" düster ", "Düster", "warm-up"], "entries": [{"effect": "a"}]})
    assert pl.tags == ["düster", "warm-up"] and pl.origin == "user" and pl.kind == "auto"
    assert parse({"name": "T", "detection": "bars", "entries": [{"effect": "a"}]}).kind == "bars"
    assert parse({"name": "T", "song": "x.wav", "entries": [{"effect": "a"}]}).kind == "song"
    with pytest.raises(ValueError):
        parse({"name": "T", "tags": ["x" * 30], "entries": [{"effect": "a"}]})
    core, c, _ = setup
    meta = c.get("/api/playlists").json["meta"]
    assert meta["kinds"]["song"] == "Für einen Song" and meta["origins"]["ai"] == "Von der KI"
    # KI-Import: Ersteller = KI, Song setzt nur das Programm, Tags bereinigt
    ans = {"playlist": {"name": "K", "origin": "user", "song": "fremd.wav", "tags": ["  Party ", "", "x" * 40],
                        "entries": [{"effect": "glut"}]}}
    prev = c.post("/api/playlists/import", json={"text": _json.dumps(ans)}).json
    assert prev["playlist"]["origin"] == "ai" and prev["playlist"]["song"] == ""
    assert prev["playlist"]["tags"] == ["Party", "x" * 24]
    text = c.post("/api/playlists/prompt", json={"wish": "x"}).json["text"]
    assert "`tags`" in text and "Ersteller" in text
