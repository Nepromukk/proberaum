"""Ende-zu-Ende gegen den Simulator: Server-Kern → DDP → simuliertes WLED."""

import socket
import time

import pytest

from lichtsteuerung.app import create_app
from lichtsteuerung.core import Core
from lichtsteuerung.sim import SimDevice


WHITE = {"name": "Weiß", "layers": [{"generator": "gradient", "colors": ["#ffffff"]}]}
RED = {"name": "Rot", "layers": [{"generator": "gradient", "colors": ["#ff0000"]}]}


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
    r = client.post("/api/live", json={"target": "*", "effect": WHITE})
    assert r.status_code == 200, r.json
    assert wait_for(lambda: all(s.frame[0] > 0 and s.frame[0] < 120 for s in sims))
    time.sleep(0.1)
    total = sum(s.estimate_ma() for s in sims)
    assert total <= 8000 * 1.001
    assert total > 7500  # Budget wird ausgenutzt, nicht übermäßig gedimmt

    # Einzelnes Gerät überschreiben, Rest bleibt (Rot teilt sich weiter das Netzteil-Budget)
    client.post("/api/live", json={"target": "adegan-101", "effect": RED})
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

    # Takt stimmt ungefähr (Messfenster 1 s)
    time.sleep(1.1)
    snap = core.engine.snapshot()
    # fester Takt plus Zusatzbilder genau auf den Beats (Taktuhr läuft auch ohne Audio)
    assert 0.8 * snap["fps_target"] <= snap["fps"] <= snap["fps_target"] + 8
    assert snap["power"]["psus"]["nt-01"]["ma"] <= 8000


def test_device_status_and_identify(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    assert wait_for(lambda: core.monitor.status().get("adegan-101", {}).get("online"), timeout=4)
    st = core.monitor.status()["adegan-101"]
    assert st["leds"] == 144 and st["pixel_mismatch"] is False

    client.post("/api/action/effect.assign", json={"effect": "aus"})
    assert wait_for(lambda: max(sims[0].frame) == 0)
    assert client.post("/api/action/device.identify", json={"device": "adegan-101", "seconds": 2}).status_code == 200
    assert wait_for(lambda: max(sims[0].frame) > 0)


def test_api_validation_errors(setup):
    core, client, sims = setup
    r = client.post("/api/devices", json={"id": "x y", "host": "1.2.3.4", "pixel_count": 10})
    assert r.status_code == 400 and "id" in r.json["error"]
    r = client.post("/api/devices", json={"id": "a", "host": "1.2.3.4", "pixel_count": 10, "psu": "fehlt"})
    assert r.status_code == 400 and "Netzteil" in r.json["error"]
    r = client.post("/api/live", json={"effect": {"name": "x", "layers": [{"generator": "gradient", "colors": ["blau"]}]}})
    assert r.status_code == 400
    r = client.post("/api/action/effect.assign", json={"effect": "gibtsnicht"})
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
    core.actions.run("effect.assign", {"effect": "regenbogen"})
    time.sleep(0.4)
    core.stop()
    core2 = Core(tmp_path / "d", use_git=False)
    core2.start()
    time.sleep(0.1)
    rt = core2.engine.runtime_state()
    core2.stop()
    assert rt["master"] == pytest.approx(0.3)
    assert rt["assignments"]["*"] == {"effect": "regenbogen"}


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
    client.post("/api/live", json={"effect": RED})
    expected = int(255 * 0.25 ** core.settings.color.gamma)  # Grenze gilt für empfundene Helligkeit
    assert wait_for(lambda: sims[0].frame[0] == expected and sims[0].frame[1] == 0)


def test_draft_is_previewed_but_never_sent(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/action/effect.assign", json={"effect": "aus"})
    assert wait_for(lambda: sims[0].frames > 3 and max(sims[0].frame) == 0)
    r = client.post("/api/draft", json={"target": "*", "effect": WHITE})
    assert r.status_code == 200 and r.json["warnings"] == []
    assert wait_for(lambda: (core.engine.draft_preview() or {}).get("adegan-101", b"\0")[0] > 0)
    time.sleep(0.2)
    assert max(sims[0].frame) == 0  # Entwurf geht nie an die Geräte
    client.post("/api/draft", json={"effect": None})
    assert wait_for(lambda: core.engine.draft_preview() is None)
    # 3D-Vorschau aus: nur prüfen, nicht rechnen
    r = client.post("/api/draft", json={"target": "*", "effect": WHITE, "render": False})
    assert r.status_code == 200 and r.json["warnings"] == []
    time.sleep(0.2)
    assert core.engine.draft_preview() is None


def test_scene_draft_is_previewed_per_target(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    client.post("/api/action/effect.assign", json={"effect": "aus"})
    scene = {"entries": [{"target": "adegan-101", "effect": "glut"}, {"target": "x", "effect": "gibtsnicht"}]}
    r = client.post("/api/scenes/preview", json={"scene": scene})
    assert r.status_code == 200 and "gibtsnicht" in r.json["warnings"][0]
    assert wait_for(lambda: max((core.engine.draft_preview() or {}).get("adegan-101", b"\0")) > 0)
    assert max(core.engine.draft_preview()["adegan-102"]) == 0   # kein Ziel in der Szene: dunkel
    time.sleep(0.2)
    assert max(sims[0].frame) == 0   # Entwurf geht nie an die Geräte
    client.post("/api/scenes/preview", json={"scene": None})
    assert wait_for(lambda: core.engine.draft_preview() is None)


def test_saving_library_effect_updates_live(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    r = client.post("/api/effects", json={"effect": RED})
    assert r.status_code == 201
    key = r.json["id"]
    client.post("/api/action/effect.assign", json={"effect": key})
    assert wait_for(lambda: sims[0].frame[0] > 200 and sims[0].frame[2] == 0)
    blue = {"name": "Rot", "layers": [{"generator": "gradient", "colors": ["#0000ff"]}]}
    assert client.put(f"/api/effects/{key}", json={"effect": blue}).status_code == 200
    assert wait_for(lambda: sims[0].frame[2] > 200 and sims[0].frame[0] == 0)
    assert client.get(f"/api/effects/{key}").json["effect"]["layers"][0]["colors"] == ["#0000ff"]
    assert client.delete(f"/api/effects/{key}").status_code == 204
    assert client.get(f"/api/effects/{key}").status_code == 404


def test_gamma_sent_linear_preview_perceptual(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    gray = {"name": "Grau", "layers": [{"generator": "gradient", "colors": ["#808080"]}]}
    client.post("/api/live", json={"effect": gray})
    expected = int(255 * (128 / 255) ** 2.2)
    assert wait_for(lambda: sims[0].frame[0] == expected)
    assert abs(core.engine.preview()["adegan-101"][0] - 128) <= 1


def test_import_ai_text_and_prompt(setup):
    core, client, sims = setup
    r = client.post("/api/effects/import", json={"text": 'Hier: ```json\n{"name": "X", "brightness": 3, "layers": []}\n```'})
    assert r.status_code == 200 and r.json["effect"]["brightness"] == 1 and r.json["warnings"]
    r = client.post("/api/effects/prompt", json={"wish": "grünes Leuchten", "effect": RED})
    assert "grünes Leuchten" in r.json["text"] and "# Aktueller Effekt" in r.json["text"]
    assert "generators" in client.get("/api/effects/schema").json["catalog"]


def test_geometry_bulk_save_and_layout_preview(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    r = client.post("/api/layout/adegan-101", json={"length_m": 0.5})
    assert r.json["local"][0][0] == pytest.approx(-0.25)
    r = client.put("/api/geometry", json={"adegan-101": {"position": [1, 2, 2.5]}, "adegan-102": {"rotation": [0, 0, 90]}})
    assert r.status_code == 200
    assert core.get_device("adegan-101").geometry.position == (1, 2, 2.5)
    assert core.get_device("adegan-102").geometry.rotation == (0, 0, 90)
    assert client.put("/api/geometry", json={"gibtsnicht": {}}).status_code == 404


def test_wled_setup_plan_and_apply(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    sims[0].presets["250"] = {"n": "Mein Lieblingspreset"}
    r = client.get("/api/devices/adegan-101/setup")
    assert r.status_code == 200
    items = {i["key"]: i for i in r.json["items"]}
    assert items["if.live.en"]["status"] == "ok"
    assert items["if.live.maxbri"]["status"] == "change"
    assert items["wifi.sleep"]["status"] == "change" and items["wifi.sleep"]["target"] is False
    assert items["preset"]["status"] == "change" and "überschreibt" in items["preset"]["hint"]
    # Nur ausgewählte Punkte werden geschrieben
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["if.live.maxbri", "preset", "def.ps"]})
    assert r.status_code == 200 and not r.json["errors"], r.json
    assert sims[0].cfg["if"]["live"]["maxbri"] is True
    assert sims[0].cfg["wifi"]["sleep"] is True          # nicht ausgewählt → unverändert
    assert sims[0].cfg["def"]["ps"] == 250
    assert sims[0].presets["250"]["n"] == "Lichtsteuerung Ausfall"
    assert sims[0].presets["250"]["seg"][0]["col"][0] == [255, 80, 16]
    after = {i["key"]: i["status"] for i in r.json["plan"]["items"]}
    assert after["if.live.maxbri"] == "ok" and after["preset"] == "ok" and after["wifi.sleep"] == "change"


def test_wled_setup_reboots_when_needed_and_warns(setup):
    """Den WLAN-Schlafmodus übernimmt WLED erst beim Neustart: dann startet das Gerät von selbst neu."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["if.live.maxbri"]})
    assert r.json["rebooted"] is False and sims[0].reboots == 0
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["wifi.sleep"]})
    assert not r.json["errors"] and r.json["rebooted"] is True and sims[0].reboots == 1
    assert sims[0].cfg["wifi"]["sleep"] is False
    assert client.post("/api/devices/adegan-101/setup", json={"keys": [], "reboot": "ja"}).status_code == 400
    # Knopf „Neu starten“ im Geräte-Inspektor
    assert client.post("/api/devices/adegan-101/reboot").status_code == 200 and sims[0].reboots == 2
    # Hinweise auf Ursachen für Verzögerung
    sims[0].cfg["hw"]["led"]["ins"][0]["pin"] = [5]
    sims[0].wifi_signal = 30
    plan = client.get("/api/devices/adegan-101/setup").json
    assert {i["key"]: i["reboot"] for i in plan["items"]}["wifi.sleep"] is True
    text = " ".join(plan["warnings"])
    assert "GPIO5" in text and "GPIO2" in text and "schwach (30 %" in text


def test_latency_measurement_suggests_lookahead(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    r = client.post("/api/latency", json={})
    assert r.status_code == 200
    res = r.json
    assert set(res["devices"]) == {"adegan-101", "adegan-102"}
    assert all(d["ok"] and d["rating"] == "gut" for d in res["devices"].values())
    assert 1 <= res["suggest_ms"] < 15 and res["current_ms"] == 30
    assert client.post("/api/latency", json={"devices": "alle"}).status_code == 400


def test_wled_setup_reports_missing_keys_and_realtime_off(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    del sims[0].cfg["wifi"]
    sims[0].cfg["if"]["live"]["en"] = False
    time.sleep(0.2)
    before = sims[0].frames
    time.sleep(0.3)
    assert sims[0].frames == before  # Realtime aus: Gerät nimmt nichts an
    items = {i["key"]: i for i in client.get("/api/devices/adegan-101/setup").json["items"]}
    assert items["wifi.sleep"]["status"] == "missing" and "Disable WiFi sleep" in items["wifi.sleep"]["hint"]
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["if.live.en", "wifi.sleep"]})
    assert r.json["applied"] == ["if.live.en"]          # fehlender Schlüssel wird nicht geraten
    assert "wifi" not in sims[0].cfg
    assert wait_for(lambda: sims[0].frames > before + 3)
    assert client.get("/api/devices/gibtsnicht/setup").status_code == 404


def test_scenes_activate_crossfade_capture(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    names = [s["id"] for s in client.get("/api/scenes").json["scenes"]]
    assert {"grundlicht", "aus", "party", "dungeon"} <= set(names)
    r = client.post("/api/scenes", json={"scene": {"name": "Rot/Blau", "fade_s": 0.6, "entries": [
        {"target": "*", "effect": "test-verlauf"}, {"target": "adegan-102", "effect": "aus"}]}})
    assert r.status_code == 201
    key = r.json["id"]
    assert client.post(f"/api/scenes/{key}/activate", json={}).json["warnings"] == []
    assert wait_for(lambda: core.engine.snapshot().get("fading"), timeout=1)   # überblendet
    assert wait_for(lambda: sims[1].frames > 0 and max(sims[1].frame) == 0 and sims[0].frame[0] > 200)
    assert client.get("/api/scenes").json["active"] == key
    client.post("/api/action/effect.assign", json={"target": "adegan-102", "effect": "glut"})
    assert wait_for(lambda: client.get("/api/scenes").json["modified"])
    cap = client.post("/api/scenes/capture", json={}).json
    assert {"target": "adegan-102", "effect": "glut"} in cap["scene"]["entries"]
    r = client.post("/api/scenes", json={"scene": {"name": "X", "entries": [{"target": "*", "effect": "fehlt"}]}})
    assert r.status_code == 400
    assert client.post("/api/action/scene.activate", json={"scene": "aus", "fade": 0}).status_code == 200


def test_scene_fade_in_bars_and_band_usage(setup):
    """Überblendung in Takten wird mit dem aktuellen Tempo umgerechnet; Band-Nutzung für die Lösch-Warnung."""
    core, client, sims = setup
    r = client.post("/api/scenes", json={"scene": {"name": "Takt", "fade_s": 2, "fade_unit": "bars",
                                                   "entries": [{"target": "*", "effect": "aus"}]}})
    key = r.json["id"]
    seen = []
    orig = core.engine.set_assignments
    core.engine.set_assignments = lambda a, fade_s=0.0: (seen.append(fade_s), orig(a, fade_s))
    core.audio.tracker.set_bpm(120, 0, manual=True)
    client.post(f"/api/scenes/{key}/activate", json={})
    assert seen[-1] == pytest.approx(4.0)   # 2 Takte bei 120 BPM
    assert client.get("/api/scenes").json["scenes"][0]["fade_unit"] in ("s", "bars")
    usage = client.get("/api/audio/band-usage").json
    assert "bass" in usage and usage["bass"]
    # Effekt mit unbekannter Quelle: Hinweis statt Fehler
    w = client.post("/api/draft", json={"effect": {"name": "x", "layers": [
        {"generator": "wave", "mods": [{"param": "opacity", "source": "sub"}]}]}}).json
    assert any("sub" in x for x in w.get("warnings", []))


def test_quit_button_saves_and_stops(setup):
    core, client, sims = setup
    called = []
    client.application.config["SHUTDOWN"] = lambda: called.append(True)
    r = client.post("/api/quit")
    assert r.status_code == 200 and "committed" in r.json
    assert (core.store.path / "logs" / "STOP").exists()   # Autostart-Wächter startet nicht neu
    assert wait_for(lambda: called, timeout=2)
    assert core.sync_data() == r.json or core.sync_data().get("skipped")   # zweiter Aufruf: nichts mehr zu tun


def test_color_calibration_and_gain(setup):
    core, client, sims = setup
    add_sims(client, sims[:2])
    client.post("/api/action/effect.assign", json={"effect": "aus"})
    assert client.post("/api/calibration", json={"color": "#ffffff", "brightness": 1}).status_code == 200
    assert wait_for(lambda: sims[0].frame[0] > 0 and sims[0].frame[0] == sims[0].frame[2])
    # Gerät 1 zu blau: Blau-Kanal halbieren
    assert client.put("/api/devices/adegan-101", json={"color_gain": [1, 1, 0.5]}).status_code == 200
    assert wait_for(lambda: abs(sims[0].frame[2] - sims[0].frame[0] / 2) <= 1)
    assert sims[1].frame[2] == sims[1].frame[0]  # anderes Gerät unverändert
    assert client.put("/api/devices/adegan-102", json={"color_gain": [1, 1, 2]}).status_code == 400
    # Standard pro Typ greift, wenn das Gerät keinen eigenen hat
    types = core.settings.model_dump(mode="json")["device_types"]
    types["roehre"]["color_gain"] = [1.0, 0.8, 1.0]
    assert client.put("/api/settings", json={"device_types": types}).status_code == 200
    assert wait_for(lambda: abs(sims[1].frame[1] - sims[1].frame[0] * 0.8) <= 1)
    assert client.get("/api/live").json["calibration"]["color"] == "#ffffff"
    client.delete("/api/calibration")
    assert wait_for(lambda: max(sims[0].frame) == 0)  # zurück auf "aus"
    assert client.get("/api/live").json["calibration"] is None


def test_asio_switch_tests_first(setup, monkeypatch):
    """ASIO wird nur gespeichert, wenn der Test in einem eigenen Prozess klappt."""
    from lichtsteuerung.audio import sources
    core, client, sims = setup
    import sys
    with monkeypatch.context() as m:                                    # wie auf Linux/macOS
        m.setattr(sys, "platform", "linux")
        r = client.post("/api/audio/asio", json={"enable": True})
    assert r.status_code == 400 and "nur unter Windows" in r.json["error"]
    assert core.settings.audio.asio is False
    assert client.post("/api/audio/asio", json={"enable": "ja"}).status_code == 400
    monkeypatch.setattr(sources, "probe_asio", lambda: {"ok": True, "devices": ["MOTU M Series"], "error": None})
    r = client.post("/api/audio/asio", json={"enable": True})
    assert r.status_code == 200 and r.json["wanted"] and r.json["devices"] == ["MOTU M Series"]
    assert core.settings.audio.asio is True
    assert client.get("/api/audio").json["asio"]["wanted"] is True
    r = client.post("/api/audio/asio", json={"enable": False})
    assert r.status_code == 200 and core.settings.audio.asio is False
    sources.configure_asio(False)


def test_mounted_devices_follow_room_size(setup):
    """Gerät an der rechten Wand bleibt dort, wenn der Raum breiter wird."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    mount = {"surface": "wall2", "along_m": 1.0, "height_m": 1.8, "angle": 90, "flip": False, "offset_m": 0.03}
    r = client.put("/api/geometry", json={"adegan-101": {"mount": mount}})
    assert r.status_code == 200, r.json
    g = core.get_device("adegan-101").geometry
    assert g.position[0] == pytest.approx(6 - 0.03) and g.rotation == (0.0, -90.0, -90.0)
    assert client.put("/api/settings", json={"room": {"width_m": 8.5}}).status_code == 200
    g = core.get_device("adegan-101").geometry
    assert g.position[0] == pytest.approx(8.5 - 0.03) and g.mount.surface == "wall2"
    assert core.store.load_devices()[0].geometry.position[0] == pytest.approx(8.5 - 0.03)   # gespeichert
    # Ungültige Montage wird abgelehnt
    r = client.put("/api/geometry", json={"adegan-101": {"mount": {"surface": "wand5"}}})
    assert r.status_code == 400
    # Zurück auf frei: Position bleibt, wie sie war
    r = client.put("/api/geometry", json={"adegan-101": {"mount": None, "position": [1, 2, 0.5]}})
    assert core.get_device("adegan-101").geometry.position == (1.0, 2.0, 0.5)


def test_effect_folders_api_and_save_into_folder(setup):
    core, client, sims = setup
    ids = [e["id"] for e in client.get("/api/effects").json["effects"]]
    r = client.get("/api/effects").json
    assert set(r["folders"]["items"]) == set(ids)                   # ohne Datei: alles oben, flach
    tree = {"items": [{"id": "drops", "name": "Drops", "items": [ids[0], {"id": "hart", "name": "Hart", "items": []}]}, *ids[1:]]}
    saved = client.put("/api/effect-folders", json=tree).json
    assert saved["items"][0]["items"][0] == ids[0]
    assert (core.store.path / "effect-folders.json").exists()
    assert client.put("/api/effect-folders", json={"items": [{"id": "X!", "name": "", "items": []}]}).status_code == 400

    # Kopie landet direkt hinter dem Original im selben Ordner
    eff = client.get(f"/api/effects/{ids[0]}").json["effect"]
    new = client.post("/api/effects", json={"effect": {**eff, "name": "Kopie", "tags": ["Drop"]},
                                           "folder": "drops", "after": ids[0]}).json["id"]
    items = client.get("/api/effect-folders").json["items"][0]["items"]
    assert items[:2] == [ids[0], new]
    # Speichern ohne folder lässt die Reihenfolge in Ruhe, mit folder wird verschoben
    client.put(f"/api/effects/{new}", json={"effect": {**eff, "name": "Kopie 2"}})
    assert client.get("/api/effect-folders").json["items"][0]["items"][1] == new
    client.put(f"/api/effects/{new}", json={"effect": {**eff, "name": "Kopie 2"}, "folder": "hart"})
    hart = client.get("/api/effect-folders").json["items"][0]["items"][-1]
    assert hart["id"] == "hart" and hart["items"] == [new]
    assert client.put(f"/api/effects/{new}", json={"effect": eff, "folder": "gibtsnicht"}).status_code == 400

    lst = {e["id"]: e for e in client.get("/api/effects").json["effects"]}
    assert lst[new]["changed"] > 0 and "tags" in lst[new]
    assert client.get("/api/state").json["effect_folders"]["items"][0]["id"] == "drops"
    client.delete(f"/api/effects/{new}")
    assert client.get("/api/effect-folders").json["items"][0]["items"][-1]["items"] == []   # gelöscht = raus


def test_draft_shows_each_layer_as_mini_strip(setup):
    """Mini-Vorschau: zum Entwurf liefert die Engine pro Ebene einen Streifen mit ihrem Beitrag."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    eff = {"name": "Zwei", "layers": [
        {"generator": "gradient", "colors": ["#ff0000"]},
        {"generator": "gradient", "colors": ["#0000ff"], "blend": "add", "opacity": 0.5},
        {"generator": "gradient", "colors": ["#00ff00"], "enabled": False}]}
    assert client.post("/api/draft", json={"effect": eff}).status_code == 200
    assert wait_for(lambda: core.engine.draft_layers() is not None)
    strips = core.engine.draft_layers()
    assert len(strips) == 3 and all(len(s) == 48 * 3 for s in strips)
    red, blue, green = strips
    assert red[0] > 200 and red[2] == 0
    assert 100 < blue[2] < 255 and blue[0] == 0          # halbe Deckkraft
    assert green[1] > 200                                # stumme Ebene zeigt, was sie täte
    client.post("/api/draft", json={"effect": None})
    assert wait_for(lambda: core.engine.draft_layers() is None)
