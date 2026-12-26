"""Live-Ansicht: Halten-Knöpfe, Freeze, Effekte, Stopp, Raumlicht, PIN für den Editor."""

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


def test_freeze_holds_picture_until_stop(setup):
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
    client.post("/api/action/live.stop", json={})
    assert wait_for(lambda: not core.engine.snapshot()["live"]["frozen"], timeout=1)


def test_live_panel_tells_which_faders_an_effect_uses(setup):
    core, client, sims = setup
    layer = {"generator": "gradient", "colors": ["#ff0000"]}
    fx = {"name": "Fader-Rot", "layers": [{**layer, "mods": [{"param": "opacity", "source": "fader2"}]}]}
    key = client.post("/api/effects", json={"effect": fx}).json["id"]
    other = {"name": "Fader-Rot", "layers": [{**layer, "mods": [{"param": "opacity", "source": "fader4"}]}]}
    r = client.post(f"/api/effects/{key}/presets", json={"name": "Vier", "effect": other})
    assert r.status_code == 201, r.json
    effects = {e["id"]: e for e in client.get("/api/live/panel").json["effects"]}
    assert effects[key]["faders"] == [2] and effects[key]["presets"][0]["faders"] == [4]
    assert effects["aus"]["faders"] == []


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


# ---------- Effekte antippen, Stopp, Raumlicht ----------

def _assigned(core):
    core.engine.sync()
    return {k: v["effect"] for k, v in (core.engine.runtime_state().get("assignments") or {}).items()}


def test_live_effect_from_library_on_target(setup):
    core, client, sims = setup
    add_sims(client, sims)
    a, b, c = (s.name for s in sims)
    assert client.put("/api/groups", json={"groups": {"links": [a], "rechts": [b, c]}}).status_code == 200
    fx = client.get("/api/live/panel").json["effects"]
    assert "feuer" in [e["id"] for e in fx] and all({"id", "name", "folder", "presets"} <= set(e) for e in fx)
    # Nichts gewählt = alle Geräte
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


def test_velocity_level_dims_flash(setup):
    """Anschlagstärke (MIDI): Flash leuchtet entsprechend schwächer."""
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


def _base_light(client, sims):
    """Gruppen links/rechts, auf allem läuft „glut“."""
    a, b, c = (s.name for s in sims)
    assert client.put("/api/groups", json={"groups": {"links": [a], "rechts": [b, c]}}).status_code == 200
    client.post("/api/action/effect.assign", json={"target": "*", "effect": "glut"})
    return a, b, c


def _target(core, client, groups):
    client.post("/api/action/live.hold_groups", json={"groups": groups})
    assert wait_for(lambda: core.engine.snapshot()["live"]["hold_groups"] == groups)


def test_tapping_running_effect_again_stops_it(setup):
    """Nochmal antippen beendet den Effekt, darunter läuft wieder, was vorher lief."""
    core, client, sims = setup
    add_sims(client, sims)
    a, b, c = _base_light(client, sims)
    # Effekt auf alle: „*“ kommt beiseite und beim Beenden zurück
    client.post("/api/action/live.effect_toggle", json={"effect": "feuer"})
    assert _assigned(core) == {a: "feuer", b: "feuer", c: "feuer"}
    client.post("/api/action/live.effect_toggle", json={"effect": "feuer"})
    assert _assigned(core) == {"*": "glut"}

    # Nur auf „rechts“, dann auf „links“ dazu: antippen mit neuem Ziel setzt, nicht beenden
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    _target(core, client, ["links"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    assert _assigned(core) == {"*": "glut", a: "regenbogen", b: "regenbogen", c: "regenbogen"}
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})   # links wieder aus
    assert _assigned(core) == {"*": "glut", b: "regenbogen", c: "regenbogen"}
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})   # rechts auch: alles zurück
    assert _assigned(core) == {"*": "glut"}
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})

    # Alles gewählt, Effekt läuft (hier von woanders gestartet): antippen beendet ihn überall
    _target(core, client, [])
    client.post("/api/action/live.effect_toggle", json={"effect": "glut"})
    assert _assigned(core) == {b: "regenbogen", c: "regenbogen"}
    # live.effect bleibt Setzen (MIDI, KI): zweimal ändert nichts
    client.post("/api/action/live.effect", json={"effect": "feuer"})
    client.post("/api/action/live.effect", json={"effect": "feuer"})
    assert _assigned(core) == {a: "feuer", b: "feuer", c: "feuer"}


def test_stop_one_effect_target_or_everything(setup):
    core, client, sims = setup
    add_sims(client, sims)
    a, b, c = _base_light(client, sims)
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    assert _assigned(core) == {"*": "glut", b: "regenbogen", c: "regenbogen"}
    # Effekt beenden, der darunter liegt: kommt danach nicht wieder
    client.post("/api/action/live.stop", json={"effect": "glut"})
    assert _assigned(core) == {b: "regenbogen", c: "regenbogen"}
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    assert _assigned(core) == {}
    assert client.post("/api/action/live.stop", json={"effect": "gibtsnicht"}).status_code == 400

    # Ziel leeren (Editor: „Stopp“ neben „Live schalten“), auch ungespeicherte Effekte
    client.post("/api/live", json={"target": "group:links", "effect": RED})
    client.post("/api/action/effect.assign", json={"target": "*", "effect": "feuer"})
    client.post("/api/action/live.stop", json={"target": "group:links"})
    assert _assigned(core) == {"*": "feuer"}

    # Alles: Effekte und Playlist enden, Lampen blenden aus
    client.post("/api/action/live.effect", json={"effect": "regenbogen"})
    client.post("/api/action/live.freeze", json={"on": True})
    client.post("/api/action/live.stop", json={})
    assert _assigned(core) == {} and core._overlays == {}
    assert wait_for(lambda: not core.engine.snapshot()["live"]["frozen"])
    assert wait_for(lambda: max(sims[0].frame) == 0, timeout=3)


def test_room_light_button_and_back(setup):
    """Raumlicht legt den eingestellten Effekt weich auf alles, aus holt zurück, was vorher lief."""
    core, client, sims = setup
    add_sims(client, sims)
    a, b, c = _base_light(client, sims)
    assert "raumlicht" in [e["id"] for e in client.get("/api/live/panel").json["effects"]]
    _target(core, client, ["rechts"])
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})
    client.post("/api/action/blackout.set", json={"on": True})
    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {"*": "raumlicht"} and core.live()["room"] == {"on": True, "effect": "raumlicht"}
    assert wait_for(lambda: not core.engine.runtime_state().get("blackout"))
    assert wait_for(lambda: max(sims[0].frame) > 0, timeout=4)
    client.post("/api/action/room.set", json={"on": True})   # schon an: bleibt
    assert _assigned(core) == {"*": "raumlicht"}

    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {"*": "glut", b: "regenbogen", c: "regenbogen"} and not core.live()["room"]["on"]
    client.post("/api/action/live.effect_toggle", json={"effect": "regenbogen"})   # nochmal antippen geht danach wie gewohnt
    assert _assigned(core) == {"*": "glut"}

    # Anderer Effekt eingestellt; ohne gemerkten Stand (z. B. nach Neustart) geht aus einfach aus
    r = client.put("/api/settings", json={"live": {"room_effect": "kerzen"}})
    assert r.status_code == 200, r.json
    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {"*": "kerzen"}
    core._room = None
    client.post("/api/action/room.toggle", json={})
    assert _assigned(core) == {}
