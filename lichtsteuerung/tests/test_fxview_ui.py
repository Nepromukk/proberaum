"""Vorschau-Werkzeuge im Effekt-Editor (static/js/fxview.js) im echten Browser: Streifen „allein / bis hier“,
Mischmodus mit Vorschau, Pixel-Ansicht mit Lupe, Einfrieren und Zeitlupe, Signal-Leiste mit Verbinden per Klick.
Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, browser, open_page, server  # noqa: E402,F401

EFFECT = {"name": "Mix-Test", "description": "", "brightness": 1, "speed": 1, "mods": [],
          "layers": [{"generator": "gradient", "colors": ["#ff2000", "#2000ff"]},
                     {"generator": "wave", "color": "#00ff80", "blend": "add", "opacity": 0.6, "waves": 2, "speed": 0.5}]}


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:   # noqa: S310 - lokaler Testserver
        return json.loads(r.read())


def test_layer_strips_pixel_lupe_freeze_and_connect(server, browser):   # noqa: F811
    # Zwei Geräte ohne echte Hardware: die Vorschau rechnet trotzdem
    for k, port in ((1, 47001), (2, 47002)):
        _post(server + "/api/devices", {"id": f"probe-{k}", "host": "127.0.0.1", "pixel_count": 30, "type": "roehre",
                                         "ddp_port": port, "http_port": port})
    fx = _post(server + "/api/effects", {"effect": EFFECT})["id"]
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.click(f'[data-fx="{fx}"]')
        # Streifen „bis hier“ erscheinen, sobald die Ebenen des Geräts ankommen
        page.wait_for_function("document.querySelector('#fxStack').classList.contains('has-mix')", timeout=6000)
        assert page.locator("#fxStack canvas[data-lmix]").count() == 2
        assert not page.is_hidden(".layer-stack-dev")          # zwei Geräte: Auswahl sichtbar
        # Mischmodus: vier Knöpfe mit Vorschau, Klick stellt um und ist rückgängig machbar
        page.wait_for_function("document.querySelector('.blend-field').classList.contains('has-prev')", timeout=3000)
        assert page.locator(".blend-opt").count() == 4
        page.click('.blend-opt[data-blend="normal"]')
        assert page.get_attribute('.blend-opt[data-blend="normal"]', "aria-pressed") == "true"
        assert "Überdecken" in page.inner_text('#fxStack [data-li="1"]')
        assert not page.is_disabled("#fxUndo")

        # Pixel-Ansicht: je Gerät ein Streifen, Lupe mit Anteil jeder Ebene
        page.click('[data-fxview="pixel"]')
        page.wait_for_selector(".px-strip")
        assert page.locator(".px-dev").count() == 2
        strip = page.locator(".px-strip").nth(1)
        box = strip.bounding_box()
        page.mouse.move(box["x"] + box["width"] * 0.4, box["y"] + box["height"] / 2)
        page.wait_for_timeout(300)
        page.mouse.move(box["x"] + box["width"] * 0.41, box["y"] + box["height"] / 2)
        page.wait_for_function("document.querySelectorAll('.px-lupe .px-layers tbody tr').length === 2", timeout=4000)
        assert "probe-2" in page.inner_text(".px-lupe") and "Pixel 13 von 30" in page.inner_text(".px-lupe")
        # Tastatur: Pfeil rechts wandert ein Pixel weiter
        page.mouse.move(5, 5)
        strip.focus()
        page.keyboard.press("ArrowRight")
        page.wait_for_function("document.querySelector('.px-lupe').innerText.includes('Pixel 2 von 30')", timeout=3000)
        page.keyboard.press("Escape")

        # Einfrieren: Bild zurück geht in den Verlauf, Weiter = wieder live
        page.click('[data-play="freeze"]')
        assert page.get_attribute('[data-play="freeze"]', "aria-pressed") == "true"
        page.wait_for_timeout(100)
        for _ in range(3):
            page.click('[data-play="back"]')
        page.wait_for_function("document.querySelector('[data-play-state]').textContent.includes('−0,')", timeout=3000)
        page.click('[data-play="freeze"]')
        page.click('[data-play="slow"]')
        page.wait_for_function("document.querySelector('[data-play-state]').textContent.startsWith('Zeitlupe')", timeout=3000)
        page.click('[data-play="live"]')
        page.click('[data-fxview="3d"]')

        # Signal-Leiste: Quelle wählen, dann Regler „Tempo“ der Ebene = gekoppelt
        page.click('#fxStack [data-li="1"]')
        rows = page.locator("#fxLayers .mod-row").count()
        page.click('.fx-signals [data-sig="kick_hit"]')
        assert page.evaluate("document.body.classList.contains('fx-connecting')")
        assert not page.is_hidden("[data-sig-connect]")
        page.locator("#fxLayers [data-params] .field.modable").filter(has_text="Tempo").first.click()
        assert page.locator("#fxLayers .mod-row").count() == rows + 1
        assert not page.evaluate("document.body.classList.contains('fx-connecting')")
        assert "Kick" in page.inner_text("#fxLayers .mod-row:last-of-type")
        # Esc bricht ab
        page.click('.fx-signals [data-sig="bass"]')
        page.keyboard.press("Escape")
        assert not page.evaluate("document.body.classList.contains('fx-connecting')")
        assert not page.errors, page.errors
    finally:
        page.close()
