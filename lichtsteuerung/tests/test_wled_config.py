"""Volle WLED-Konfiguration: lesen, ändern, sichern, wiederherstellen, übertragen (gegen den Simulator)."""

from test_integration import add_sims, setup  # noqa: F401

from lichtsteuerung.wled_config import diff, needs_reboot, patch_for


def test_patch_for_list_values_keeps_the_rest_of_the_list():
    cfg = {"hw": {"led": {"ins": [{"len": 48, "pin": [2], "order": 0}]}}}
    p = patch_for(cfg, "hw.led.ins.0.order", 1)
    assert p == {"hw": {"led": {"ins": [{"len": 48, "pin": [2], "order": 1}]}}}
    assert patch_for(cfg, "def.bri", 9) == {"def": {"bri": 9}}


def test_diff_and_reboot_rules():
    old = {"def": {"on": True, "bri": 128}, "light": {"tr": {"dur": 7}}}
    new = {"def": {"on": True, "bri": 64}, "light": {"tr": {"dur": 7}}, "x": 1}
    assert diff(old, new) == {"def": {"bri": 64}, "x": 1}
    assert not needs_reboot({"def": {"bri": 1}}) and needs_reboot({"hw": {"led": {"maxpwr": 1}}})
    assert needs_reboot({"id": {"mdns": "x"}}) and not needs_reboot({"id": {"name": "x"}})


def test_read_write_and_reboot(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    r = client.get("/api/devices/adegan-101/wled")
    assert r.status_code == 200
    fields = {f["path"]: f["value"] for f in r.json["fields"]}
    assert fields["def.bri"] == 128 and fields["hw.led.ins.0.order"] == 0
    assert "hw.led.total" in fields and r.json["cfg"]["if"]["live"]["en"] is True
    r = client.put("/api/devices/adegan-101/wled", json={"patch": {"def": {"bri": 40}}})
    assert r.status_code == 200 and r.json["rebooted"] is False
    assert sims[0].cfg["def"]["bri"] == 40 and sims[0].reboots == 0
    r = client.put("/api/devices/adegan-101/wled", json={"patch": {"hw": {"led": {"maxpwr": 1800}}}})
    assert r.json["rebooted"] is True and sims[0].reboots == 1   # LED-Hardware wirkt erst nach Neustart
    client.put("/api/devices/adegan-101/wled", json={"patch": {"hw": {"led": {"ledma": 40}}}, "reboot": False})
    assert sims[0].reboots == 1
    assert client.put("/api/devices/adegan-101/wled", json={"patch": {}}).status_code == 400
    assert client.put("/api/devices/adegan-101/wled", json={"patch": "x"}).status_code == 400


def test_backup_restore_without_network(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    r = client.get("/api/devices/adegan-101/wled/backup")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    backup = r.json
    assert backup["cfg"]["def"]["bri"] == 128 and "presets" in backup
    sims[0].cfg["def"]["bri"] = 3
    backup["cfg"]["nw"]["ins"][0]["ssid"] = "Fremd"
    r = client.post("/api/devices/adegan-101/wled/restore", json={"backup": backup, "reboot": False})
    assert r.status_code == 200, r.json
    assert sims[0].cfg["def"]["bri"] == 128
    assert sims[0].cfg["nw"]["ins"][0]["ssid"] == "Licht"     # Netzwerk wird nie überschrieben
    assert client.post("/api/devices/adegan-101/wled/restore", json={"backup": {"x": 1}}).status_code == 400


def test_copy_parts_to_other_devices(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    sims[0].cfg["if"]["live"]["timeout"] = 100
    sims[0].cfg["light"]["tr"]["dur"] = 0
    sims[0].cfg["hw"]["led"]["ins"][0]["pin"] = [3]
    r = client.post("/api/devices/adegan-101/wled/copy",
                    json={"targets": ["adegan-102", "adegan-101"], "parts": ["realtime", "light"]})
    assert r.status_code == 200 and r.json == {"done": ["adegan-102"], "errors": []}
    assert sims[1].cfg["if"]["live"]["timeout"] == 100 and sims[1].cfg["light"]["tr"]["dur"] == 0
    assert sims[1].cfg["hw"]["led"]["ins"][0]["pin"] == [2]       # Pins bleiben gerätespezifisch
    assert client.post("/api/devices/adegan-101/wled/copy",
                       json={"targets": ["adegan-102"], "parts": ["pins"]}).status_code == 400
    assert client.post("/api/devices/adegan-101/wled/copy", json={"targets": [], "parts": ["light"]}).status_code == 400
