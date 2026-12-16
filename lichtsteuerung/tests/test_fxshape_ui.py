"""Formbilder im Effekt-Editor (static/js/fxshape.js) im echten Browser: jede der sechs Ebenen-Arten bekommt ihr Bild,
Ziehen an einem Griff ändert das Feld der Ebene (rückgängig machbar), im Farbverlauf verschiebt Ziehen im Balken
die Position. Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_design import DESKTOP, browser, open_page, server  # noqa: E402,F401

EFFECT = {"name": "Form-Test", "description": "", "brightness": 1, "speed": 1, "mods": [], "layers": [
    {"generator": "gradient", "colors": ["#ff2000", "#2000ff"], "repeat": 2},
    {"generator": "wave", "color": "#00ff80", "blend": "add", "waves": 2, "width": 0.4},
    {"generator": "chase", "color": "#ff8000", "blend": "add", "length": 0.2},
    {"generator": "strobe", "colors": ["#ffffff"], "blend": "add", "speed": 4, "duration": 0.04},
    {"generator": "scanner", "color": "#ff1040", "blend": "add"},
    {"generator": "ripple", "colors": ["#ffffff"], "blend": "add", "trigger": "time", "rate": 3},
]}
GENS = [x["generator"] for x in EFFECT["layers"]]


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:   # noqa: S310 - lokaler Testserver
        return json.loads(r.read())


def _handle(page, hid: str) -> tuple[float, float]:
    """Bildschirm-Position eines Griffs im Formbild (Griffe liegen in canvas._h, Koordinaten in CSS-Pixeln)."""
    pos = page.evaluate("""(id) => {
        const cv = document.querySelector('.fshape-canvas');
        const h = (cv._h || []).find((x) => x.id === id);
        if (!h) return null;
        const r = cv.getBoundingClientRect();
        return [r.left + h.x, r.top + h.y];
    }""", hid)
    assert pos, f"Griff {hid} fehlt"
    return pos[0], pos[1]


def _drag(page, hid: str, dx: float, dy: float = 0) -> None:
    x, y = _handle(page, hid)
    page.mouse.move(x, y)
    page.mouse.down()
    for k in range(1, 6):
        page.mouse.move(x + dx * k / 5, y + dy * k / 5)
    page.mouse.up()


def _value(page, key: str) -> float:
    return float(page.input_value(f'#fxLayers [data-pk="{key}"] input[type=number]'))


def test_shape_views_with_handles(server, browser):   # noqa: F811
    fx = _post(server + "/api/effects", {"effect": EFFECT})["id"]
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.click(f'[data-fx="{fx}"]')
        for li, gen in enumerate(GENS):
            page.click(f'#fxStack [data-li="{li}"]')
            page.wait_for_selector(f'.fshape-canvas[data-shape="{gen}"]', timeout=3000)
            page.locator(".fshape").scroll_into_view_if_needed()
            page.wait_for_function("(document.querySelector('.fshape-canvas')._h || []).length > 0", timeout=3000)

        # Welle: Griff „Breite“ nach rechts = breiter, Feld zieht mit, Rückgängig stellt zurück
        page.click('#fxStack [data-li="1"]')
        page.locator(".fshape").scroll_into_view_if_needed()
        page.wait_for_function("(document.querySelector('.fshape-canvas')._h || []).length > 0", timeout=3000)
        before = _value(page, "width")
        _drag(page, "W", 25)
        assert _value(page, "width") > before + 0.03
        assert not page.is_disabled("#fxUndo")
        page.click("#fxUndo")
        page.wait_for_timeout(200)
        assert abs(_value(page, "width") - before) < 1e-6
        # Grundhelligkeit nach oben ziehen
        page.locator(".fshape").scroll_into_view_if_needed()
        page.wait_for_function("(document.querySelector('.fshape-canvas')._h || []).length > 0", timeout=3000)
        _drag(page, "M", 0, -30)
        assert _value(page, "min") > 0.1

        # Strobo: Griff am ersten Blitz = Blitzdauer
        page.click('#fxStack [data-li="3"]')
        page.locator(".fshape").scroll_into_view_if_needed()
        page.wait_for_function("(document.querySelector('.fshape-canvas')._h || []).length > 0", timeout=3000)
        _drag(page, "D", 12)
        assert _value(page, "duration") > 0.045

        # Farbverlauf: im Balken waagrecht ziehen verschiebt die Position
        page.click('#fxStack [data-li="0"]')
        cv = page.locator(".fshape-canvas")
        cv.scroll_into_view_if_needed()
        page.wait_for_function("(document.querySelector('.fshape-canvas')._h || []).length > 0", timeout=3000)
        box = cv.bounding_box()
        page.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + 40)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] * 0.4, box["y"] + 40, steps=4)
        page.mouse.up()
        assert _value(page, "offset") > 0.05
        assert not page.errors, page.errors
    finally:
        page.close()
