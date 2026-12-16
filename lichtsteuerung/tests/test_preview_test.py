"""Test ohne Musik: Impulse und festgehaltene Abschnitte wirken nur auf den Entwurf in der Vorschau."""

import time

from test_integration import add_sims, setup, wait_for  # noqa: F401

# Weiß nur, wenn kein Drop läuft (Abschnitts-Quelle umgekehrt)
NOT_DROP = {"name": "Nicht Drop", "layers": [{"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
                                               "mods": [{"param": "opacity", "source": "sec_drop", "amount": 1,
                                                         "invert": True, "attack": 0, "release": 0}]}]}
# Weiß beim Kick-Impuls, klingt ab
ON_KICK = {"name": "Kick", "layers": [{"generator": "gradient", "colors": ["#ffffff"], "opacity": 0,
                                       "mods": [{"param": "opacity", "source": "kick_hit", "amount": 1,
                                                 "attack": 0, "release": 2}]}]}


def first(core):
    return (core.engine.draft_preview() or {}).get("adegan-101", b"\0")[0]


def test_section_is_held_for_the_draft_only(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/action/effect.assign", json={"effect": "aus"})
    assert client.post("/api/draft", json={"target": "*", "effect": NOT_DROP}).status_code == 200
    assert wait_for(lambda: first(core) > 100)                    # ohne Musik: kein Drop → hell
    assert client.post("/api/draft/test", json={"section": "drop"}).status_code == 200
    assert wait_for(lambda: first(core) == 0)                     # Drop festgehalten → dunkel
    time.sleep(0.2)
    assert max(sims[0].frame) == 0                                # Lampen bleiben unberührt
    client.post("/api/draft/test", json={"section": None})
    assert wait_for(lambda: first(core) > 100)                    # „Echt“ → wieder hell


def test_pulse_fires_once_and_section_resets_without_draft(setup):
    core, client, sims = setup
    add_sims(client, sims[:1])
    client.post("/api/draft", json={"target": "*", "effect": ON_KICK})
    assert wait_for(lambda: core.engine.draft_preview() is not None)
    assert first(core) == 0
    client.post("/api/draft/test", json={"pulse": "kick_hit"})
    assert wait_for(lambda: first(core) > 100)
    client.post("/api/draft/test", json={"section": "quiet"})
    client.post("/api/draft", json={"effect": None})
    assert wait_for(lambda: core.engine.draft_preview() is None)
    assert wait_for(lambda: core.engine._test_section is None)


def test_unknown_values_are_rejected(setup):
    _, client, _ = setup
    assert client.post("/api/draft/test", json={"pulse": "boom"}).status_code == 400
    assert client.post("/api/draft/test", json={"section": "chorus"}).status_code == 400


def test_draft_info_for_editor_graphs(setup):
    """Werte für die Grafiken im Editor: modulierte Parameter, Modulation (Quelle, Ergebnis), Impulse, Formel-Werte."""
    core, client, sims = setup
    add_sims(client, sims[:1])
    eff = {**ON_KICK, "layers": [*ON_KICK["layers"], {"generator": "formula", "bright": "kick", "color": "x"}]}
    client.post("/api/draft", json={"target": "*", "effect": eff})
    assert wait_for(lambda: core.engine.draft_info() is not None)
    client.post("/api/draft/test", json={"pulse": "kick_hit"})
    seen = []

    def got_kick():
        info = core.engine.draft_info()
        seen.append(info)
        return info and "kick_hit" in info["ctx"]["trig"]
    assert wait_for(got_kick)
    info = seen[-1]
    lay = info["layers"][0]
    assert lay["m"][0][0] == 1.0 or lay["m"][0][1] > 0.5        # Quelle (Impuls) bzw. Ergebnis kurz danach
    assert 0 < lay["p"]["opacity"] <= 1
    assert set(info["layers"][1]["v"]) == {"sec", "kick", "drop"}
    assert {"lv", "sec", "bu", "beat", "bpm", "fad", "tm"} <= set(info["ctx"])
    assert info["fx"]["brightness"] == 1.0 and info["fx"]["m"] == []
    # Impulse werden nur einmal ausgeliefert
    assert "kick_hit" not in core.engine.draft_info()["ctx"]["trig"]
    client.post("/api/draft", json={"effect": None})
    assert wait_for(lambda: core.engine.draft_info() is None)


def test_draft_info_carries_layers_of_one_device(setup):
    """Ebenen eines Geräts für Streifen „allein / bis hier“ und Pixel-Lupe: erstes Gerät im Ziel oder das gewählte."""
    import base64

    core, client, sims = setup
    add_sims(client, sims[:2])
    eff = {"name": "Zwei", "layers": [{"generator": "gradient", "colors": ["#ff0000"]},
                                      {"generator": "gradient", "colors": ["#0000ff"], "blend": "add", "opacity": 0.5},
                                      {"generator": "gradient", "colors": ["#00ff00"], "enabled": False}]}
    client.post("/api/draft", json={"target": "*", "effect": eff})
    assert wait_for(lambda: (core.engine.draft_info() or {}).get("dl"))
    dl = core.engine.draft_info()["dl"]
    first = sims[0].name
    assert dl["dev"] == first and dl["n"] == sims[0].pixels and len(dl["L"]) == 3
    px = base64.b64decode(dl["L"][0]["c"])
    assert len(px) == 4 * dl["n"] and tuple(px[:4]) == (255, 0, 0, 255)     # Rot, volle Deckung
    assert dl["L"][1]["o"] == 0.5 and dl["L"][1]["b"] == "add"
    assert dl["L"][2]["e"] is False and tuple(base64.b64decode(dl["L"][2]["c"])[:4]) == (0, 255, 0, 255)
    # anderes Gerät wählen (auch über /api/draft mit „inspect“)
    assert client.post("/api/draft/inspect", json={"device": sims[1].name}).status_code == 200
    assert wait_for(lambda: ((core.engine.draft_info() or {}).get("dl") or {}).get("dev") == sims[1].name)
    client.post("/api/draft", json={"target": first, "effect": eff, "inspect": sims[1].name})
    # nicht im Ziel: das erste Gerät im Ziel
    assert wait_for(lambda: ((core.engine.draft_info() or {}).get("dl") or {}).get("dev") == first)
    assert client.post("/api/draft/inspect", json={"device": 5}).status_code == 400
    client.post("/api/draft", json={"effect": None})
