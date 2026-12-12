"""Ausfall-Grundlicht „dunkel“ und Hinweis, wenn WLED beim Neustart nicht lange genug das letzte Bild hält."""

from test_integration import add_sims, setup  # noqa: F401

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
