"""Ausfall-Grundlicht „dunkel“ und Hinweis, wenn WLED beim Neustart nicht lange genug das letzte Bild hält."""

from test_integration import add_sims, setup, wait_for  # noqa: F401

from lichtsteuerung import wled
from lichtsteuerung.models import Settings
from lichtsteuerung.wled_setup import fallback_state


def test_default_timeout_holds_last_frame_through_a_restart():
    assert Settings().setup.realtime_timeout_s >= 8


def test_off_is_black_but_on():
    s = Settings()
    s.setup.fallback_effect = "off"
    st = fallback_state(s)
    assert st["on"] is True and st["seg"][0]["col"][0] == [0, 0, 0]


def test_dark_fallback_preset_and_short_timeout_warning(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    assert client.put("/api/settings", json={"setup": {"fallback_effect": "off", "realtime_timeout_s": 2.5}}).status_code == 200
    plan = client.get("/api/devices/adegan-101/setup").json
    assert any("letzte Bild" in w for w in plan["warnings"])
    items = {i["key"]: i for i in plan["items"]}
    assert "dunkel" in items["preset"]["target"] and items["if.live.timeout"]["target"] == 25
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["preset", "if.live.timeout"]})
    assert not r.json["errors"], r.json
    assert sims[0].presets["250"]["seg"][0]["col"][0] == [0, 0, 0]
    client.put("/api/settings", json={"setup": {"realtime_timeout_s": 10}})
    plan = client.get("/api/devices/adegan-101/setup").json
    assert not any("letzte Bild" in w for w in plan["warnings"])
    assert {i["key"]: i for i in plan["items"]}["if.live.timeout"]["target"] == 100


def _preset_item(plan):
    return next(i for i in plan["items"] if i["key"] == "preset")


def test_preset_is_saved_while_streaming(setup):
    """WLED schreibt Presets nicht, solange Realtime-Daten gelten. Danach muss es wieder unsere Bilder zeigen."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.put("/api/settings", json={"setup": {"fallback_color": "#ff5010"}})
    assert wait_for(lambda: sims[0].live)
    assert not client.post("/api/devices/adegan-101/setup", json={"keys": ["preset"]}).json["errors"]
    # Andere Farbe: Name bleibt gleich, die Tabelle muss den Unterschied trotzdem zeigen
    client.put("/api/settings", json={"setup": {"fallback_color": "#ff6810"}})
    item = _preset_item(client.get("/api/devices/adegan-101/setup").json)
    assert item["status"] == "change" and "#ff5010" in item["current"] and "#ff6810" in item["target"]
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["preset"]})
    assert not r.json["errors"] and _preset_item(r.json["plan"])["status"] == "ok"
    assert sims[0].presets["250"]["seg"][0]["col"][0] == [255, 104, 16]
    assert sims[0].lor == 0 and wait_for(lambda: sims[0].live)


def test_wled_switched_off_is_reported_and_fixed(setup):
    """Nach dem Timeout zeigt WLED seinen eigenen Zustand: ausgeschaltet bliebe es trotz richtigem Preset dunkel."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/devices/adegan-101/setup", json={"keys": ["preset"]})
    sims[0].state["on"] = False
    item = _preset_item(client.get("/api/devices/adegan-101/setup").json)
    assert item["status"] == "change" and item["current"].endswith("aus")
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["preset"]})
    assert not r.json["errors"] and sims[0].state["on"] is True


def test_live_is_resumed_when_saving_fails(setup, monkeypatch):
    core, client, sims = setup
    add_sims(client, sims[:1])
    assert wait_for(lambda: sims[0].live)
    real = wled.post_json

    def broken(host, path, data, *args, **kw):
        if "psave" in data:
            raise wled.WledError("Zeitüberschreitung")
        return real(host, path, data, *args, **kw)

    monkeypatch.setattr(wled, "post_json", broken)
    r = client.post("/api/devices/adegan-101/setup", json={"keys": ["preset"]})
    assert any("Zeitüberschreitung" in e for e in r.json["errors"]) and sims[0].lor == 0
