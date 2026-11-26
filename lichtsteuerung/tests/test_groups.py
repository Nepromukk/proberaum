"""Gruppen: Verwaltung über die API, an/aus in der Live-Ansicht, Flash/Strobo nur auf Gruppen."""

import time

from lichtsteuerung.core import Core

from test_integration import RED, add_sims, setup, wait_for  # noqa: F401  (Fixture)

REMOTE = {"REMOTE_ADDR": "192.168.50.23"}


def lit(sim) -> bool:
    return max(sim.frame) > 0


def white(px: bytes) -> bool:
    return px[0] > 50 and px[0] == px[1] == px[2]


def groups_of(client):
    return {d["id"]: d["groups"] for d in client.get("/api/state").json["devices"]}


def test_manage_groups_and_validation(setup):
    core, client, sims = setup
    add_sims(client, sims)
    r = client.put("/api/groups", json={"groups": {"decke": ["adegan-101", "adegan-102"], "fackeln": ["adegan-103"],
                                                   "alle röhren": ["adegan-101", "adegan-102", "adegan-103"]}})
    assert r.status_code == 200, r.json
    assert r.json["groups"] == ["alle röhren", "decke", "fackeln"]
    assert groups_of(client) == {"adegan-101": ["alle röhren", "decke"], "adegan-102": ["alle röhren", "decke"],
                                 "adegan-103": ["alle röhren", "fackeln"]}
    assert client.get("/api/live/panel").json["groups"] == ["alle röhren", "decke", "fackeln"]
    assert client.put("/api/groups", json={"groups": {"a,b": []}}).status_code == 400
    assert client.put("/api/groups", json={"groups": {"x": [], "X": []}}).status_code == 400
    assert client.put("/api/groups", json={"groups": {"x": ["gibt-es-nicht"]}}).status_code == 404
    assert groups_of(client)["adegan-103"] == ["alle röhren", "fackeln"]   # nichts halb gespeichert


def test_group_off_and_hold_targets(setup):
    core, client, sims = setup
    add_sims(client, sims)
    client.put("/api/groups", json={"groups": {"decke": ["adegan-101", "adegan-102"], "fackeln": ["adegan-102", "adegan-103"]}})
    client.post("/api/live", json={"effect": RED})
    assert wait_for(lambda: all(s.frames > 2 and lit(s) for s in sims))
    # Gruppe aus, auch von einem fremden Gerät ohne PIN erlaubt
    client.put("/api/pin", json={"pin": "4711"})
    guest = client.application.test_client()
    assert guest.post("/api/action/group.toggle", json={"group": "fackeln"}, environ_base=REMOTE).status_code == 200
    # 102 ist in decke (an) und fackeln (aus): aus gewinnt
    assert wait_for(lambda: lit(sims[0]) and not lit(sims[1]) and not lit(sims[2]), timeout=1)
    assert wait_for(lambda: core.engine.snapshot()["live"]["groups_off"] == ["fackeln"], timeout=1)
    # Flash nur auf die Decke: 101 und 102 weiß (Flash geht auch über "aus"), 103 bleibt dunkel
    assert guest.post("/api/action/live.hold_groups", json={"groups": ["decke"]}, environ_base=REMOTE).status_code == 200
    client.post("/api/action/live.flash", json={"on": True})
    assert wait_for(lambda: white(sims[0].frame[:3]) and white(sims[1].frame[:3]) and not lit(sims[2]), timeout=1)
    client.post("/api/action/live.flash", json={"on": False})
    client.post("/api/action/group.set", json={"group": "fackeln", "on": True})
    assert wait_for(lambda: all(lit(s) and s.frame[1] == 0 for s in sims), timeout=1)   # wieder rot
    client.put("/api/pin", json={"pin": None})


def test_rename_follows_scenes_and_assignments(setup):
    core, client, sims = setup
    add_sims(client, sims)
    client.put("/api/groups", json={"groups": {"decke": ["adegan-101"], "boden": ["adegan-102"]}})
    r = client.post("/api/scenes", json={"scene": {"name": "Deckenrot", "entries": [
        {"target": "*", "effect": "aus"}, {"target": "group:decke", "effect": "test-verlauf"},
        {"target": "group:boden", "effect": "glut"}]}})
    key = r.json["id"]
    client.post(f"/api/scenes/{key}/activate", json={"fade": 0})
    client.post("/api/action/group.set", json={"group": "decke", "on": False})
    assert wait_for(lambda: "group:decke" in core.engine.runtime_state().get("assignments", {}), timeout=1)
    r = client.put("/api/groups", json={"groups": {"oben": ["adegan-101"]}, "renames": {"decke": "oben"}})
    assert r.status_code == 200
    # boden gelöscht, Szene nutzt sie noch: Hinweis
    assert any("boden" in w and "Deckenrot" in w for w in r.json["warnings"])
    scene = next(s for s in client.get("/api/scenes").json["scenes"] if s["id"] == key)
    assert {"target": "group:oben", "effect": "test-verlauf"} in scene["entries"]
    assert wait_for(lambda: "group:oben" in core.engine.runtime_state().get("assignments", {}), timeout=1)
    assert wait_for(lambda: core.engine.snapshot()["live"]["groups_off"] == ["oben"], timeout=1)


def test_groups_off_survive_restart(tmp_path):
    core = Core(tmp_path / "daten")
    core.start()
    core.actions.run("group.set", {"group": "fackeln", "on": False})
    time.sleep(0.2)
    core.stop()
    core2 = Core(tmp_path / "daten")
    core2.start()
    try:
        assert wait_for(lambda: core2.engine.snapshot().get("live", {}).get("groups_off") == ["fackeln"], timeout=1)
    finally:
        core2.stop()
