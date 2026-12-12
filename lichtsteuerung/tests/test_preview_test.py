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
