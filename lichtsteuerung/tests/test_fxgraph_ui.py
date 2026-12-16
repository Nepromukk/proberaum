"""Grafiken im Effekt-Editor (static/js/fxgraph.js) im echten Browser: Formel-Graph, Hüllkurve mit Griffen,
Live-Werte vom Entwurf und Schnell-Knöpfe am Regler. Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, browser, open_page, server  # noqa: E402,F401

EFFECT = {"name": "Graph-Test", "description": "", "brightness": 1, "speed": 1, "mods": [],
          "layers": [{"generator": "formula", "colors": ["#ff3080", "#30a0ff"], "color": "x + t * 0.1",
                      "bright": "wave(x * 3 - t) * (0.3 + 0.7 * bass)", "speed": 0.5,
                      "mods": [{"param": "b", "source": "beat", "amount": 0.5, "attack": 0, "release": 0.3}]}]}


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:   # noqa: S310 - lokaler Testserver
        return json.loads(r.read())


def test_formula_graph_envelope_and_quick_buttons(server, browser):   # noqa: F811
    fx = _post(server + "/api/effects", {"effect": EFFECT})["id"]
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.click(f'[data-fx="{fx}"]')
        page.wait_for_selector(".fgraph-canvas")
        # Live-Werte vom Entwurf kommen an (3D-Vorschau ist von Anfang an an)
        page.wait_for_function("document.querySelector('[data-gstate]').textContent === 'live'", timeout=5000)
        chips = page.eval_on_selector_all("[data-gpin]", "els => els.map(e => e.dataset.gpin)")
        assert set(chips) == {"t", "bass"}
        # Variable festhalten: Regler erscheint, nochmal antippen = loslassen
        page.click('[data-gpin="bass"]')
        assert page.locator('[data-gpinv="bass"]').count() == 1
        page.click('[data-gunpin="bass"]')
        assert page.locator('[data-gpinv="bass"]').count() == 0
        # Zeitspur zeichnet ohne Fehler
        page.click('[data-gmode="zeit"]')
        page.wait_for_timeout(300)
        page.click('[data-gmode="kurve"]')

        # Hüllkurve: Griff R nach rechts ziehen = längeres Abklingen, Feld zieht mit
        env = page.locator(".mod-env").first
        env.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        box = env.bounding_box()
        handles = page.evaluate("document.querySelector('.mod-env')._h")
        r = next(h for h in handles if h["id"] == "R")
        page.mouse.move(box["x"] + r["x"], box["y"] + r["y"])
        page.mouse.down()
        page.mouse.move(box["x"] + r["x"] + 40, box["y"] + r["y"], steps=4)
        page.mouse.up()
        release = float(page.input_value('[data-mf="release"] input[type=number]'))
        assert release > 0.3
        assert not page.is_disabled("#fxUndo")

        # Schnell-Knopf am Regler „Tempo“: koppelt an Bass, nochmal = weg
        rows = page.locator("#fxLayers .mod-row").count()
        speed = page.locator("#fxLayers [data-params] .field.modable").filter(has_text="Tempo").first
        speed.locator('[data-quick="bass"]').click()
        assert page.locator("#fxLayers .mod-row").count() == rows + 1
        speed = page.locator("#fxLayers [data-params] .field.modable").filter(has_text="Tempo").first
        assert speed.locator('[data-quick="bass"]').get_attribute("aria-pressed") == "true"
        speed.locator('[data-quick="bass"]').click()
        assert page.locator("#fxLayers .mod-row").count() == rows
        # Live-Punkt am modulierten Regler „Regler B“
        page.wait_for_function("[...document.querySelectorAll('.mod-live')].some(d => !d.hidden)", timeout=3000)
        assert not page.errors, page.errors
    finally:
        page.close()
