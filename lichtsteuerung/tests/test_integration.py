"""Ende-zu-Ende gegen den Simulator: Server-Kern → DDP → simuliertes WLED."""

import socket
import time

import pytest

from lichtsteuerung.app import create_app
from lichtsteuerung.core import Core
from lichtsteuerung.sim import SimDevice


def free_port(kind=socket.SOCK_DGRAM) -> int:
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def setup(tmp_path):
    sims = [SimDevice(f"adegan-10{i + 1}", 144, free_port(), free_port(socket.SOCK_STREAM),
                      bind="127.0.0.1", index=i) for i in range(3)]
    for s in sims:
        s.start()
    core = Core(tmp_path / "daten")
    core.start()
    app, hub = create_app(core)
    client = app.test_client()
    yield core, client, sims
    core.stop()
    for s in sims:
        s.stop()


def add_sims(client, sims, psu=None):
    for s in sims:
        r = client.post("/api/devices", json={
            "id": s.name, "host": "127.0.0.1", "pixel_count": s.pixels, "type": "roehre",
            "ddp_port": s.ddp_port, "http_port": s.http_port, "psu": psu})
        assert r.status_code == 201, r.json


def test_end_to_end_stream_and_limits(setup):
    core, client, sims = setup
    assert client.post("/api/psus", json={"id": "nt-01", "rated_current_a": 10}).status_code == 201
    add_sims(client, sims, psu="nt-01")

    # Standard-Grundlicht kommt sofort an
    assert wait_for(lambda: all(s.live and s.frames > 5 for s in sims))

    # Volles Weiß: Netzteil 8 A Budget, 3 Röhren → je ca. 2,67 A
    r = client.post("/api/action/test.set", json={"effect": "solid", "values": {"color": "#ffffff", "brightness": 1}})
    assert r.status_code == 200
    assert wait_for(lambda: all(s.frame[0] > 0 and s.frame[0] < 120 for s in sims))
    time.sleep(0.1)
    total = sum(s.estimate_ma() for s in sims)
    assert total <= 8000 * 1.001
    assert total > 7500  # Budget wird ausgenutzt, nicht übermäßig gedimmt

    # Einzelnes Gerät überschreiben, Rest bleibt (Rot teilt sich weiter das Netzteil-Budget)
    client.post("/api/action/test.set", json={"target": "adegan-101", "effect": "solid",
                                              "values": {"color": "#ff0000", "brightness": 1}})
    assert wait_for(lambda: sims[0].frame[1] == 0 and sims[0].frame[0] > 0)
    assert sims[1].frame[1] > 0
    assert sum(s.estimate_ma() for s in sims) <= 8000 * 1.001

    # Blackout → alles schwarz, Strom nur noch Ruhestrom
    client.post("/api/action/blackout.set", json={"on": True})
    assert wait_for(lambda: all(max(s.frame) == 0 for s in sims))
    client.post("/api/action/blackout.set", json={"on": False})

    # Ausgabe aus → nichts kommt mehr an
    client.post("/api/action/output.set", json={"on": False})
    time.sleep(0.15)
    before = [s.frames for s in sims]
    time.sleep(0.3)
    assert [s.frames for s in sims] == before
    client.post("/api/action/output.set", json={"on": True})
    assert wait_for(lambda: all(s.frames > b for s, b in zip(sims, before)))

    # Takt stimmt ungefähr (Ziel 50 Bilder/s, Messfenster 1 s)
    time.sleep(1.1)
    snap = core.engine.snapshot()
    assert 40 <= snap["fps"] <= 60
    assert snap["power"]["psus"]["nt-01"]["ma"] <= 8000


def test_device_status_and_identify(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    assert wait_for(lambda: core.monitor.status().get("adegan-101", {}).get("online"), timeout=4)
    st = core.monitor.status()["adegan-101"]
    assert st["leds"] == 144 and st["pixel_mismatch"] is False

    client.post("/api/action/test.set", json={"effect": "off"})
    assert wait_for(lambda: max(sims[0].frame) == 0)
    assert client.post("/api/action/device.identify", json={"device": "adegan-101", "seconds": 2}).status_code == 200
    assert wait_for(lambda: max(sims[0].frame) > 0)


def test_api_validation_errors(setup):
    core, client, sims = setup
    r = client.post("/api/devices", json={"id": "x y", "host": "1.2.3.4", "pixel_count": 10})
    assert r.status_code == 400 and "id" in r.json["error"]
    r = client.post("/api/devices", json={"id": "a", "host": "1.2.3.4", "pixel_count": 10, "psu": "fehlt"})
    assert r.status_code == 400 and "Netzteil" in r.json["error"]
    r = client.post("/api/action/test.set", json={"effect": "solid", "values": {"color": "blau"}})
    assert r.status_code == 400
    r = client.post("/api/action/gibtsnicht", json={})
    assert r.status_code == 400
    r = client.put("/api/devices/unbekannt", json={"name": "x"})
    assert r.status_code == 404


def test_psu_rename_and_delete_update_devices(setup):
    core, client, sims = setup
    client.post("/api/psus", json={"id": "nt-01", "rated_current_a": 10})
    add_sims(client, sims[:2], psu="nt-01")
    assert client.put("/api/psus/nt-01", json={"id": "nt-decke"}).status_code == 200
    assert {d.psu for d in core.devices} == {"nt-decke"}
    assert client.delete("/api/psus/nt-decke").status_code == 204
    assert {d.psu for d in core.devices} == {None}


def test_discovery_scan_finds_simulator(setup):
    core, client, sims = setup
    from lichtsteuerung.discovery import probe
    f = probe("127.0.0.1", sims[0].http_port, settings=core.settings)
    dev = f.to_device(core.settings)
    assert dev.id == "adegan-101" and dev.type == "roehre" and dev.ddp_port == sims[0].ddp_port


def test_runtime_survives_restart(tmp_path):
    core = Core(tmp_path / "d", use_git=False)
    core.start()
    core.actions.run("master.set", {"value": 0.3})
    core.actions.run("test.set", {"effect": "rainbow", "values": {"speed": 1.0}})
    time.sleep(0.4)
    core.stop()
    core2 = Core(tmp_path / "d", use_git=False)
    core2.start()
    time.sleep(0.1)
    rt = core2.engine.runtime_state()
    core2.stop()
    assert rt["master"] == pytest.approx(0.3)
    assert rt["assignments"]["*"]["effect"] == "rainbow"


def test_type_from_hostname_when_missing(setup):
    core, client, sims = setup
    r = client.post("/api/devices", json={"id": "adegan-104", "host": "10.0.0.14", "pixel_count": 144})
    assert r.status_code == 201
    assert r.json["type"] == "roehre" and r.json["geometry"]["shape"] == "line"
    r = client.post("/api/devices", json={"id": "leih-bar", "host": "10.0.0.50", "pixel_count": 60})
    assert r.status_code == 201 and r.json["type"] is None
    r = client.put("/api/settings", json={"device_types": {}})
    assert r.status_code == 400 and "roehre" in r.json["error"]


def test_brightness_cap(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.put("/api/devices/adegan-101", json={"max_brightness": 0.25})
    client.post("/api/action/test.set", json={"effect": "solid", "values": {"color": "#ff0000", "brightness": 1}})
    assert wait_for(lambda: sims[0].frame[0] == 63 and sims[0].frame[1] == 0)
