"""Segmente: LEDs eines Controllers aufteilen, jedes Teil wie ein eigenes Gerät."""

import numpy as np
import pytest

from lichtsteuerung import power, segments
from lichtsteuerung.models import Device, DevicesFile, Settings

from test_integration import RED, add_sims, setup, wait_for  # noqa: F401  (Fixture)

BLUE = {"name": "Blau", "layers": [{"generator": "gradient", "colors": ["#0000ff"]}]}


def px(sim, i: int) -> tuple[int, int, int]:
    return tuple(sim.frame[i * 3:i * 3 + 3])


def split(client, ctrl, *ranges, **extra):
    r = client.put(f"/api/devices/{ctrl}/segments",
                   json={"segments": [{"name": f"Teil {i + 1}", "start": s, "count": n} for i, (s, n) in enumerate(ranges)],
                         **extra})
    assert r.status_code == 200, r.json
    return r.json


def test_model_checks():
    ctrl = Device(id="adegan-101", host="10.0.0.1", pixel_count=100)
    ok = [ctrl, Device(id="adegan-101.1", controller="adegan-101", start=0, pixel_count=40),
          Device(id="adegan-101.2", controller="adegan-101", start=40, pixel_count=60)]
    DevicesFile(devices=ok)
    with pytest.raises(ValueError, match="überschneiden"):
        DevicesFile(devices=[*ok[:2], Device(id="x", controller="adegan-101", start=39, pixel_count=2)])
    with pytest.raises(ValueError, match="hinter dem Ende"):
        DevicesFile(devices=[ctrl, Device(id="x", controller="adegan-101", start=90, pixel_count=11)])
    with pytest.raises(ValueError, match="gibt es nicht"):
        DevicesFile(devices=[Device(id="x", controller="weg", pixel_count=5)])
    with pytest.raises(ValueError, match="selbst ein Segment"):
        DevicesFile(devices=[*ok, Device(id="y", controller="adegan-101.1", pixel_count=5)])
    with pytest.raises(ValueError, match="IP-Adresse"):
        Device(id="z", pixel_count=5)


def test_rig_inherits_and_shares_power():
    s = Settings()
    ctrl = Device(id="c", host="h", pixel_count=10, groups=["decke"], max_brightness=0.5,
                  current_limit_a=0.1, type="roehre")
    a = Device(id="c.1", controller="c", start=0, pixel_count=5, groups=["links"])
    b = Device(id="c.2", controller="c", start=5, pixel_count=5, max_brightness=0.2)
    rig = segments.build([ctrl, a, b], s)
    units = {u.id: u for u in rig.units}
    assert set(units) == {"c.1", "c.2"} and rig.parts == {"c": [("c.1", 0), ("c.2", 5)]}
    assert units["c.1"].groups == ["decke", "links"] and units["c.1"].max_brightness == 0.5
    assert units["c.2"].max_brightness == 0.2
    # 10 LEDs voll weiß ≈ 610 mA, Grenze 100 mA gilt für beide Segmente zusammen
    frames = {u: np.ones((5, 3), np.float32) for u in ("c.1", "c.2")}
    rep = power.apply_limits(frames, [ctrl, a, b], [], s, rig.owner)
    assert rep.device_ma["c"] == pytest.approx(100, abs=1)
    assert rep.device_factor["c.1"] == rep.device_factor["c.2"] < 0.2


def test_default_geometry_keeps_line_in_place():
    s = Settings()
    ctrl = Device(id="c", host="h", pixel_count=101, geometry={"shape": "line", "length_m": 2.0,
                                                               "position": (1.0, 1.0, 2.0), "rotation": (0, 0, 90)})
    g = segments.default_geometry(ctrl, 50, 51, s)   # zweite Hälfte
    assert g.length_m == pytest.approx(1.0)
    assert g.position == pytest.approx((1.0, 1.5, 2.0))   # um 90° gedreht: entlang y


def test_from_wled():
    state = {"seg": [{"id": 0, "start": 0, "stop": 30, "n": "Links"}, {"id": 1, "start": 30, "stop": 30},
                     {"id": 2, "start": 30, "stop": 144}]}
    assert segments.from_wled(state) == [{"name": "Links", "start": 0, "count": 30},
                                         {"name": "Segment 3", "start": 30, "count": 114}]


def test_split_render_send_and_inherit(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.put("/api/groups", json={"groups": {"decke": ["adegan-101"]}})
    client.post("/api/live", json={"effect": RED, "target": "adegan-101"})
    r = split(client, "adegan-101", (0, 44), (44, 50))   # LED 95–144 ohne Segment
    assert r["segments"] == ["adegan-101.1", "adegan-101.2"]
    devs = {d["id"]: d for d in client.get("/api/state").json["devices"]}
    assert devs["adegan-101"]["segments"] == ["adegan-101.1", "adegan-101.2"]
    assert devs["adegan-101.2"]["start"] == 44 and devs["adegan-101.2"]["limit_a"] == devs["adegan-101"]["limit_a"]
    sim = sims[0]
    # Effekt vom Controller gilt für beide Segmente, Rest bleibt dunkel, alles in einem Bild
    assert wait_for(lambda: px(sim, 0)[0] > 0 and px(sim, 60)[0] > 0 and px(sim, 120) == (0, 0, 0))
    # eigener Effekt auf einem Segment
    client.post("/api/live", json={"effect": BLUE, "target": "adegan-101.2"})
    assert wait_for(lambda: px(sim, 0)[0] > 0 and px(sim, 60)[2] > 0 and px(sim, 60)[0] == 0)
    # Gruppe des Controllers gilt auch für die Segmente
    client.post("/api/action/group.set", json={"group": "decke", "on": False})
    assert wait_for(lambda: max(sim.frame) == 0, timeout=1)
    client.post("/api/action/group.set", json={"group": "decke", "on": True})
    # Blinken des Controllers: alle Segmente
    client.post("/api/action/device.identify", json={"device": "adegan-101", "seconds": 1})
    grey = lambda p: p[0] == p[1] == p[2] > 0
    assert wait_for(lambda: grey(px(sim, 0)) and px(sim, 60) == px(sim, 0), timeout=1.5)


def test_segments_edit_delete_and_api_errors(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    split(client, "adegan-101", (0, 72), (72, 72))
    client.put("/api/devices/adegan-101.1", json={"name": "Links", "groups": ["x"]})
    client.post("/api/scenes", json={"scene": {"name": "S", "entries": [{"target": "adegan-101.2", "effect": "glut"}]}})
    # .1 behalten (Bereich geändert), .2 löschen, neues dazu → .3
    r = client.put("/api/devices/adegan-101/segments", json={"segments": [
        {"id": "adegan-101.1", "name": "Links", "start": 0, "count": 100}, {"name": "Rest", "start": 100, "count": 44}]})
    assert r.status_code == 200 and r.json["segments"] == ["adegan-101.1", "adegan-101.3"]
    assert any("adegan-101.2" in w for w in r.json["warnings"])
    devs = {d["id"]: d for d in client.get("/api/state").json["devices"]}
    assert devs["adegan-101.1"]["groups"] == ["x"] and devs["adegan-101.1"]["pixel_count"] == 100
    # Fehler: Überschneidung, zu lang, Segment eines Segments
    bad = client.put("/api/devices/adegan-101/segments", json={"segments": [{"start": 0, "count": 80}, {"start": 70, "count": 10}]})
    assert bad.status_code == 400 and "überschneiden" in bad.json["error"]
    assert client.put("/api/devices/adegan-101/segments", json={"segments": [{"start": 140, "count": 10}]}).status_code == 400
    assert client.put("/api/devices/adegan-101.1/segments", json={"segments": []}).status_code == 400
    assert client.put("/api/devices/adegan-101", json={"pixel_count": 50}).status_code == 400   # Segmente passen nicht mehr
    # Einrichten und Status laufen über den Controller
    assert client.get("/api/devices/adegan-101.1/setup").status_code == 200
    # WLED-Segmente lesen
    sims[1].state["seg"] = [{"id": 0, "start": 0, "stop": 100, "n": "Vorne"}, {"id": 1, "start": 100, "stop": 144}]
    r = client.get("/api/devices/adegan-102/wled-segments")
    assert r.json["segments"] == [{"name": "Vorne", "start": 0, "count": 100}, {"name": "Segment 2", "start": 100, "count": 44}]
    # Controller löschen: Segmente gehen mit
    assert client.delete("/api/devices/adegan-101").status_code == 204
    assert [d["id"] for d in client.get("/api/state").json["devices"]] == ["adegan-102"]


def test_unsplit_gives_effect_back(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    split(client, "adegan-101", (0, 144))
    client.post("/api/live", json={"effect": BLUE, "target": "adegan-101.1"})
    assert wait_for(lambda: px(sims[0], 10)[2] > 0)
    split(client, "adegan-101")   # wieder ungeteilt: Effekt des Segments landet auf dem Gerät
    assert wait_for(lambda: px(sims[0], 140)[2] > 0, timeout=1)
    assert wait_for(lambda: "adegan-101" in core.engine.runtime_state()["assignments"], timeout=1)
