"""Live-Ansicht: Halten-Knöpfe, Freeze, Fadernamen, PIN für den Editor."""

import json
import subprocess
import time

import pytest

from lichtsteuerung import engine as engine_mod
from lichtsteuerung.access import Access

from test_integration import RED, add_sims, setup, wait_for  # noqa: F401  (Fixture)

REMOTE = {"REMOTE_ADDR": "192.168.50.23"}
CHASE = {"name": "Lauf", "layers": [{"generator": "chase", "colors": ["#ff0000"], "speed": 2.0, "width": 0.2}]}


def white(px: bytes) -> bool:
    """Weiß (Strombegrenzung senkt alle Kanäle gleich ab)."""
    return px[0] > 50 and px[0] == px[1] == px[2]


def test_flash_beats_blackout_and_releases(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/live", json={"effect": RED})
    client.post("/api/action/blackout.set", json={"on": True})
    assert wait_for(lambda: sims[0].frames > 2 and max(sims[0].frame) == 0)
    client.post("/api/action/live.flash", json={"on": True})
    assert wait_for(lambda: white(sims[0].frame[:3]), timeout=1)
    assert wait_for(lambda: core.engine.snapshot()["live"]["flash"], timeout=1)
    client.post("/api/action/live.flash", json={"on": False})
    assert wait_for(lambda: max(sims[0].frame) == 0, timeout=1)


def test_hold_ends_by_itself_when_browser_goes_quiet(setup, monkeypatch):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/action/effect.assign", json={"effect": "aus"})
    monkeypatch.setattr(engine_mod, "HOLD_TIMEOUT", 0.3)
    client.post("/api/action/live.flash", json={})     # "an" ist Standard
    assert wait_for(lambda: sims[0].frame[0] > 0, timeout=1)
    t0 = time.monotonic()
    assert wait_for(lambda: sims[0].frame[0] == 0, timeout=2)
    assert time.monotonic() - t0 < 1.0


def test_strobe_uses_configured_effect_and_flashes(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/live", json={"effect": RED})
    seen = set()
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        client.post("/api/action/live.strobe", json={"on": True})
        seen.add(sims[0].frame[:3])
        time.sleep(0.01)
    client.post("/api/action/live.strobe", json={"on": False})
    assert any(white(f) for f in seen) and bytes(3) in seen   # weiße Blitze, dazwischen dunkel
    assert not any(f[0] > 0 and f[1] == 0 for f in seen)      # rot ist überdeckt
    assert wait_for(lambda: sims[0].frame[0] > 0 and sims[0].frame[1] == 0, timeout=1)   # wieder rot
    # Unbekannter Strobo-Effekt: fällt auf den eingebauten zurück
    s = client.get("/api/state").json["settings"]
    client.put("/api/settings", json={"live": {"strobe_effect": "gibt-es-nicht"}})
    assert client.post("/api/action/live.strobe", json={"on": True}).status_code == 200
    client.post("/api/action/live.strobe", json={"on": False})
    assert s["live"]["strobe_effect"] == "strobo"


def test_freeze_holds_picture_until_scene_change(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/live", json={"effect": CHASE})
    assert wait_for(lambda: sims[0].frames > 5)
    client.post("/api/action/live.freeze", json={"on": True})
    assert wait_for(lambda: core.engine.snapshot()["live"]["frozen"], timeout=1)
    time.sleep(0.15)
    a = sims[0].frame
    time.sleep(0.3)
    assert sims[0].frame == a            # Lauflicht steht
    client.post("/api/action/master.set", json={"value": 0.0})
    assert wait_for(lambda: max(sims[0].frame) == 0, timeout=1)   # Master wirkt trotzdem
    client.post("/api/action/master.set", json={"value": 1.0})
    client.post("/api/action/scene.activate", json={"scene": "aus", "fade": 0})
    assert wait_for(lambda: not core.engine.snapshot()["live"]["frozen"], timeout=1)


def test_live_panel_fader_names(setup):
    core, client, sims = setup
    fx = {"name": "Fader-Rot", "layers": [{"generator": "gradient", "colors": ["#ff0000"],
                                            "mods": [{"param": "opacity", "source": "fader2"}]}]}
    r = client.post("/api/effects", json={"effect": fx})
    assert r.status_code == 201, r.json
    key = r.json["id"]
    r = client.post("/api/scenes", json={"scene": {"name": "Mit Fadern", "faders": ["", "Intensität", "", "Nebel"],
                                                   "entries": [{"target": "*", "effect": key}]}})
    assert r.status_code == 201, r.json
    scene = next(s for s in client.get("/api/live/panel").json["scenes"] if s["id"] == r.json["id"])
    # Fader 2 vom Effekt genutzt und benannt, Fader 4 nur benannt
    assert scene["faders"] == [{"index": 2, "name": "Intensität"}, {"index": 4, "name": "Nebel"}]
    assert r.json["scene"]["faders"] == ["", "Intensität", "", "Nebel"]
    bad = client.post("/api/scenes", json={"scene": {"name": "X", "faders": ["x" * 30]}})
    assert bad.status_code == 400


def test_pin_protects_editor_but_not_live(setup):
    core, client, sims = setup
    assert client.get("/api/state", environ_base=REMOTE).status_code == 200   # ohne PIN alles offen
    assert client.put("/api/pin", json={"pin": "12a"}).status_code == 400
    assert client.put("/api/pin", json={"pin": "4711"}).json == {"set": True}   # vom Rechner selbst

    guest = client.application.test_client()   # anderes Gerät, eigene Sitzung
    assert guest.get("/api/state").status_code == 200                        # localhost immer
    assert guest.get("/api/state", environ_base=REMOTE).status_code == 401
    assert b"PIN" in guest.get("/editor", environ_base=REMOTE).data          # PIN-Seite statt Editor
    assert guest.get("/", environ_base=REMOTE).headers["Location"].endswith("/live")
    assert guest.get("/live", environ_base=REMOTE).status_code == 200
    assert guest.get("/api/live/panel", environ_base=REMOTE).status_code == 200
    assert guest.get("/api/help", environ_base=REMOTE).json["pages"]   # Hilfe auch in der Live-Ansicht
    assert guest.get("/static/style.css", environ_base=REMOTE).status_code == 200
    assert guest.post("/api/action/master.set", json={"value": 0.5}, environ_base=REMOTE).status_code == 200
    assert guest.post("/api/action/effect.assign", json={"effect": "aus"}, environ_base=REMOTE).status_code == 401
    for name in ("live.stop", "room.toggle"):   # Stopp und Raumlicht braucht der DJ am Handy ohne PIN
        assert guest.post(f"/api/action/{name}", json={}, environ_base=REMOTE).status_code == 200
    assert guest.get("/api/pin", environ_base=REMOTE).json == {"set": True, "ok": False, "local": False}
    assert client.get("/api/state", environ_base=REMOTE).status_code == 200   # wer die PIN setzt, bleibt drin

    assert guest.post("/api/pin/login", json={"pin": "0000"}, environ_base=REMOTE).status_code == 403
    assert guest.post("/api/pin/login", json={"pin": "4711"}, environ_base=REMOTE).status_code == 200
    assert guest.get("/api/state", environ_base=REMOTE).status_code == 200
    # Neue PIN: alte Anmeldungen gelten nicht mehr
    client.put("/api/pin", json={"pin": "123456"})
    assert guest.get("/api/state", environ_base=REMOTE).status_code == 401
    client.put("/api/pin", json={"pin": None})
    assert guest.get("/api/state", environ_base=REMOTE).status_code == 200


def test_pin_stays_out_of_git(tmp_path):
    from lichtsteuerung.core import Core
    core = Core(tmp_path / "daten")
    core.access.set_pin("2468")
    secret = json.loads((tmp_path / "daten" / "secret.json").read_text())
    assert "2468" not in json.dumps(secret) and secret["pin"]["hash"]
    assert Access(tmp_path / "daten").check("2468") and not Access(tmp_path / "daten").check("1357")
    if core.store.git_enabled:
        out = subprocess.run(["git", "status", "--porcelain", "--ignored"], cwd=tmp_path / "daten",
                             capture_output=True, text=True).stdout
        assert "!! secret.json" in out


# ---------- Effekt-Pads der Szene ----------

def _assigned(core):
    core.engine.sync()
    return {k: v["effect"] for k, v in (core.engine.runtime_state().get("assignments") or {}).items()}


def test_scene_effect_pads_hold_toggle_set_on_chosen_groups(setup):
    core, client, sims = setup
    add_sims(client, sims)
    a, b, c = (s.name for s in sims)
    assert client.put("/api/groups", json={"groups": {"links": [a], "rechts": [b, c]}}).status_code == 200
    r = client.post("/api/scenes", json={"scene": {"name": "Pads", "entries": [{"target": "*", "effect": "glut"}],
                                                   "pads": [{"effect": "test-weiss", "mode": "hold"},
                                                            {"effect": "regenbogen", "mode": "toggle"},
                                                            None,
                                                            {"effect": "feuer", "mode": "set", "name": "Feuer!"}]}})
    assert r.status_code == 201
    sid = r.json["id"]
    client.post(f"/api/scenes/{sid}/activate", json={"fade": 0})
    panel = next(s for s in client.get("/api/live/panel").json["scenes"] if s["id"] == sid)
    assert [p and p["label"] for p in panel["pads"]] == ["Test: Weiß 30 %", "Regenbogen", None, "Feuer!"]

    # Halten, nichts gewählt = alle Geräte, Loslassen = zurück zur Szene
    client.post("/api/action/pad.press", json={"slot": 1})
    assert _assigned(core) == {"*": "glut", a: "test-weiss", b: "test-weiss", c: "test-weiss"}
    assert core.live()["scene"]["pads"] == [1]
    client.post("/api/action/pad.press", json={"slot": 1, "on": False})
    assert _assigned(core) == {"*": "glut"} and core.live()["scene"]["pads"] == []

    # Umschalten nur auf Gruppe „rechts“
    client.post("/api/action/live.hold_groups", json={"groups": ["rechts"]})
    assert wait_for(lambda: core.engine.snapshot()["live"]["hold_groups"] == ["rechts"])
    client.post("/api/action/pad.press", json={"slot": 2})
    client.post("/api/action/pad.press", json={"slot": 2, "on": False})     # Loslassen ändert nichts
    assert _assigned(core) == {"*": "glut", b: "regenbogen", c: "regenbogen"}
    # Halten-Pad auf denselben Geräten löst ab, danach geht es zur Szene zurück, nicht zum Regenbogen
    client.post("/api/action/pad.press", json={"slot": 1})
    client.post("/api/action/pad.press", json={"slot": 1, "on": False})
    assert _assigned(core) == {"*": "glut"}
    assert not core.scene_modified

    # Setzen bleibt und markiert die Szene als geändert
    client.post("/api/action/live.hold_groups", json={"groups": ["links"]})
    assert wait_for(lambda: core.engine.snapshot()["live"]["hold_groups"] == ["links"])
    client.post("/api/action/pad.press", json={"slot": 4})
    assert _assigned(core) == {"*": "glut", a: "feuer"} and core.scene_modified

    assert client.post("/api/action/pad.press", json={"slot": 3}).status_code == 400   # leerer Platz
    client.post(f"/api/scenes/{sid}/activate", json={"fade": 0})                    # Szene neu = Pads weg
    assert _assigned(core) == {"*": "glut"}


def test_scene_pads_need_existing_effects(setup):
    core, client, sims = setup
    r = client.post("/api/scenes", json={"scene": {"name": "X", "pads": [{"effect": "gibtsnicht"}]}})
    assert r.status_code == 400 and "gibtsnicht" in r.json["error"]
    r = client.post("/api/scenes", json={"scene": {"name": "X", "pads": [{"effect": "glut"}] * 9}})
    assert r.status_code == 400


def test_live_effect_from_library_on_target(setup):
    core, client, sims = setup
    add_sims(client, sims)
    a, b, c = (s.name for s in sims)
    assert client.put("/api/groups", json={"groups": {"links": [a], "rechts": [b, c]}}).status_code == 200
    fx = client.get("/api/live/panel").json["effects"]
    assert "feuer" in [e["id"] for e in fx] and all({"id", "name", "folder", "presets"} <= set(e) for e in fx)
    # Ohne Szene, nichts gewählt = alle Geräte
    assert core.active_scene is None
    assert client.post("/api/action/live.effect", json={"effect": "feuer"}).status_code == 200
    assert _assigned(core) == {a: "feuer", b: "feuer", c: "feuer"}   # „*“ ist verdeckt und fällt weg
    # Nur auf die gewählte Gruppe, mit Preset-Feld (leer = ohne)
    client.post("/api/action/live.hold_groups", json={"groups": ["rechts"]})
    assert wait_for(lambda: core.engine.snapshot()["live"]["hold_groups"] == ["rechts"])
    client.post("/api/action/live.effect", json={"effect": "regenbogen", "preset": None})
    assert _assigned(core) == {a: "feuer", b: "regenbogen", c: "regenbogen"}
    # Unbekannter Effekt: Fehler, nichts geändert
    assert client.post("/api/action/live.effect", json={"effect": "gibtsnicht"}).status_code in (400, 404)
    assert _assigned(core)[b] == "regenbogen"


def test_velocity_level_dims_flash_and_pads(setup):
    """Anschlagstärke (MIDI): Flash und Effekt-Pads leuchten entsprechend schwächer."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/action/live.flash", json={"on": True})
    assert wait_for(lambda: white(sims[0].frame[:3]), timeout=1)
    full = sims[0].frame[0]
    client.post("/api/action/live.flash", json={"on": False})
    time.sleep(0.1)
    client.post("/api/action/live.flash", json={"on": True, "level": 0.5})
    assert wait_for(lambda: 0 < sims[0].frame[0] and abs(sims[0].frame[0] - full / 2) <= 3, timeout=1)
    client.post("/api/action/live.flash", json={"on": False})

    r = client.post("/api/scenes", json={"scene": {"name": "Anschlag", "entries": [{"target": "*", "effect": "aus"}],
                                                   "pads": [{"effect": "test-weiss", "mode": "hold"}]}})
    client.post(f"/api/scenes/{r.json['id']}/activate", json={"fade": 0})
    client.post("/api/action/pad.press", json={"slot": 1})
    assert wait_for(lambda: sims[0].frame[0] > 10, timeout=1)
    time.sleep(0.2)
    pad_full = sims[0].frame[0]
    client.post("/api/action/pad.press", json={"slot": 1, "on": False})
    client.post("/api/action/pad.press", json={"slot": 1, "level": 0.5})
    # Effekt-Helligkeit halb (die Gamma-Korrektur macht daraus deutlich weniger als die Hälfte der Ausgabewerte)
    assert wait_for(lambda: 0 < sims[0].frame[0] < pad_full * 0.6, timeout=1)


def _scene_with_pads(client, sims):
    a, b, c = (s.name for s in sims)
    assert client.put("/api/groups", json={"groups": {"links": [a], "rechts": [b, c]}}).status_code == 200
    r = client.post("/api/scenes", json={"scene": {"name": "Stopp", "entries": [{"target": "*", "effect": "glut"}],
                                                   "pads": [{"effect": "regenbogen", "mode": "toggle"},
                                                            {"effect": "feuer", "mode": "set"}]}})
    client.post(f"/api/scenes/{r.json['id']}/activate", json={"fade": 0})
    return r.json["id"], a, b, c


def _target(core, client, groups):
    client.post("/api/action/live.hold_groups", json={"groups": groups})
    assert wait_for(lambda: core.engine.snapshot()["live"]["hold_groups"] == groups)


def test_tapping_running_pad_or_effect_again_stops_it(setup):
    """Nochmal antippen beendet: Pad „Setzen“ und Effekte aus der Live-Ansicht, darunter läuft wieder die Szene."""
    core, client, sims = setup
    add_sims(client, sims)
    sid, a, b, c = _scene_with_pads(client, sims)
    client.post("/api/action/pad.press", json={"slot": 2})
    assert _assigned(core) == {"*": "glut", a: "feuer", b: "feuer", c: "feuer"} and core.live()["scene"]["pads"] == [2]
    client.post("/api/action/pad.press", json={"slot": 2})
    assert _assigned(core) == {"*": "glut"} and core.live()["scene"]["pads"] == []

    # Effekt auf alle: „*“ der Szene kommt beiseite und beim Beenden zurück
    client.post("/api/action/live.effect_toggle", json={"effect": "feuer"})
    assert _assigned(core) == {a: "feuer", b: "feuer", c: "feuer"}
    client.post("/api/action/live.effect_toggle", json={"effect": "feuer"})
    assert _assigned(core) == {"*": "glut"} and core.active_scene == sid

    # Nur auf „rechts“, dann auf „links“ dazu: antippen mit neuem Ziel setzt, nicht beenden
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    _target(core, client, ["links"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    assert _assigned(core) == {"*": "glut", a: "regenbogen", b: "regenbogen", c: "regenbogen"}
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})   # links wieder aus
    assert _assigned(core) == {"*": "glut", b: "regenbogen", c: "regenbogen"}
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})   # rechts auch: zurück zur Szene
    assert _assigned(core) == {"*": "glut"}
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})

    # Alles gewählt, Effekt läuft (hier aus der Szene): antippen beendet ihn überall
    _target(core, client, [])
    client.post("/api/action/live.effect_toggle", json={"effect": "glut"})
    assert _assigned(core) == {b: "regenbogen", c: "regenbogen"} and core.scene_modified
    # live.effect bleibt Setzen (MIDI, KI): zweimal ändert nichts
    client.post("/api/action/live.effect", json={"effect": "feuer"})
    client.post("/api/action/live.effect", json={"effect": "feuer"})
    assert _assigned(core) == {a: "feuer", b: "feuer", c: "feuer"}


def test_stop_one_effect_target_or_everything(setup):
    core, client, sims = setup
    add_sims(client, sims)
    sid, a, b, c = _scene_with_pads(client, sims)
    _target(core, client, ["rechts"])
    client.post("/api/action/pad.press", json={"slot": 1})
    assert _assigned(core) == {"*": "glut", b: "regenbogen", c: "regenbogen"}
    # Effekt beenden, der unter dem Pad liegt: kommt nach dem Pad nicht wieder
    client.post("/api/action/live.stop", json={"effect": "glut"})
    assert _assigned(core) == {b: "regenbogen", c: "regenbogen"} and core.scene_modified
    client.post("/api/action/pad.press", json={"slot": 1})
    assert _assigned(core) == {} and core.live()["scene"]["pads"] == []
    assert client.post("/api/action/live.stop", json={"effect": "gibtsnicht"}).status_code == 400

    # Ziel leeren (Editor: „Stopp“ neben „Live schalten“), auch ungespeicherte Effekte
    client.post("/api/live", json={"target": "group:links", "effect": RED})
    client.post("/api/action/effect.assign", json={"target": "*", "effect": "feuer"})
    client.post("/api/action/live.stop", json={"target": "group:links"})
    assert _assigned(core) == {"*": "feuer"}

    # Alles: Szene, Pads und Playlist enden, Lampen blenden aus
    client.post(f"/api/scenes/{sid}/activate", json={"fade": 0})
    client.post("/api/action/pad.press", json={"slot": 2})
    client.post("/api/action/live.freeze", json={"on": True})
    client.post("/api/action/live.stop", json={})
    assert _assigned(core) == {} and core.active_scene is None and core.live()["scene"]["pads"] == []
    assert wait_for(lambda: not core.engine.snapshot()["live"]["frozen"])
    assert wait_for(lambda: max(sims[0].frame) == 0, timeout=3)


def test_room_light_button_and_back(setup):
    """Raumlicht legt den eingestellten Effekt weich auf alles, aus holt Szene und Pads zurück."""
    core, client, sims = setup
    add_sims(client, sims)
    sid, a, b, c = _scene_with_pads(client, sims)
    assert "raumlicht" in [e["id"] for e in client.get("/api/live/panel").json["effects"]]
    client.post("/api/action/pad.press", json={"slot": 1})
    client.post("/api/action/blackout.set", json={"on": True})
    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {"*": "raumlicht"} and core.live()["room"] == {"on": True, "effect": "raumlicht"}
    assert core.active_scene is None and core.live()["scene"]["pads"] == []
    assert wait_for(lambda: not core.engine.runtime_state().get("blackout"))
    assert wait_for(lambda: max(sims[0].frame) > 0, timeout=4)
    client.post("/api/action/room.set", json={"on": True})   # schon an: bleibt
    assert _assigned(core) == {"*": "raumlicht"}

    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {"*": "glut", a: "regenbogen", b: "regenbogen", c: "regenbogen"}
    assert core.active_scene == sid and core.live()["scene"]["pads"] == [1] and not core.live()["room"]["on"]
    client.post("/api/action/pad.press", json={"slot": 1})   # das Pad holt danach wie gewohnt die Szene zurück
    assert _assigned(core) == {"*": "glut"}

    # Anderer Effekt eingestellt; ohne gemerkten Stand (z. B. nach Neustart) geht aus einfach aus
    r = client.put("/api/settings", json={"live": {"room_effect": "kerzen"}})
    assert r.status_code == 200, r.json
    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {"*": "kerzen"}
    core._room = None
    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {}
