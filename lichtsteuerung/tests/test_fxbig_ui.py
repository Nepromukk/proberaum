"""Großansicht im Effekt-Editor (static/js/fxbig.js) im echten Browser: öffnet als Dialog über allem, Regler der
gewählten Ebene, X/Y-Pad stellt zwei Werte (Zeiger und Pfeiltasten), Esc schließt und der Inspektor zeigt die neuen
Werte, Rückgängig geht. Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, PHONE, browser, open_page, server  # noqa: E402,F401

EFFECT = {"name": "Gross-Test", "description": "", "brightness": 1, "speed": 1, "mods": [], "layers": [
    {"generator": "gradient", "colors": ["#ff2000", "#2000ff"]},
    {"generator": "wave", "color": "#00ff80", "blend": "add", "waves": 2, "speed": 0.5}]}


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:   # noqa: S310 - lokaler Testserver
        return json.loads(r.read())


def _num(page, scope: str, key: str) -> float:
    return float(page.input_value(f'{scope} [data-pk="{key}"] input[type=number]'))


def test_big_view_with_xy_pad(server, browser):   # noqa: F811
    fx = _post(server + "/api/effects", {"effect": EFFECT})["id"]
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.click(f'[data-fx="{fx}"]')
        page.click('#fxStack [data-li="1"]')
        page.click("[data-fxbig]")
        dlg = page.locator('.fx-big[role="dialog"]')
        assert dlg.is_visible()
        assert page.evaluate("document.activeElement.matches('[data-big-close]')")
        assert page.input_value("[data-big-layer]") == "1"                     # die Ebene aus dem Inspektor
        assert page.input_value('[data-xy="x"]') == "waves" and page.input_value('[data-xy="y"]') == "speed"
        assert _num(page, "[data-big-fields]", "waves") == 2

        # Zeiger: rechts oben = viel Wellen, schnell
        pad = page.locator(".xy-pad").bounding_box()
        page.mouse.click(pad["x"] + pad["width"] * 0.75, pad["y"] + pad["height"] * 0.25)
        waves, speed = _num(page, "[data-big-fields]", "waves"), _num(page, "[data-big-fields]", "speed")
        assert 14 <= waves <= 16 and 4 <= speed <= 6
        # Pfeiltasten: ein Schritt nach rechts
        page.focus(".xy-pad")
        page.keyboard.press("ArrowRight")
        assert abs(_num(page, "[data-big-fields]", "waves") - (waves + 0.1)) < 1e-6
        # Achse wechseln
        page.select_option('[data-xy="y"]', "width")
        page.wait_for_function("document.querySelector('.xy-read').textContent.includes('Y Breite')", timeout=2000)

        page.keyboard.press("Escape")
        assert not dlg.is_visible()
        assert abs(_num(page, "#fxLayers", "waves") - (waves + 0.1)) < 1e-6     # Inspektor zeigt den neuen Wert
        page.click("#fxUndo")
        page.wait_for_timeout(200)
        assert _num(page, "#fxLayers", "waves") == 2
        assert not page.errors, page.errors
    finally:
        page.close()


def test_big_view_on_phone_keeps_close_button_free(server, browser):   # noqa: F811
    fx = _post(server + "/api/effects", {"effect": {**EFFECT, "name": "Gross-Handy"}})["id"]
    page = open_page(browser, server + "/editor", PHONE, "effekte")
    try:
        page.evaluate(f"document.querySelector('[data-fx=\"{fx}\"]').click()")
        page.wait_for_timeout(300)
        page.evaluate("document.querySelector('[data-fxbig]').click()")
        close = page.locator("[data-big-close]").bounding_box()
        xy = page.locator(".fx-big-xy").bounding_box()
        panel = page.locator(".fx-big-panel").bounding_box()
        assert close["y"] + close["height"] <= xy["y"]                 # Schließen nicht verdeckt
        assert xy["y"] + xy["height"] <= panel["y"]                     # Pad und Regler überlappen nicht
        page.keyboard.press("Escape")
        assert not page.locator(".fx-big").is_visible()
        assert not page.errors, page.errors
    finally:
        page.close()
