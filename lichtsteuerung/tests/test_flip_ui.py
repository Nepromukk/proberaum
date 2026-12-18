"""„Richtung wechseln bei“ im Effekt-Editor: Felder erscheinen erst mit gewählter Quelle, Schwelle nur bei Pegeln.
Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_fxshape_ui import _post  # noqa: E402
from test_ui_design import DESKTOP, browser, open_page, server  # noqa: E402,F401

EFFECT = {"name": "Flip-Test", "layers": [{"generator": "chase", "color": "#ff8000"}]}


def test_flip_fields_follow_source(server, browser):   # noqa: F811
    fx = _post(server + "/api/effects", {"effect": EFFECT})["id"]
    page = open_page(browser, server + "/editor", DESKTOP, "effekte")
    try:
        page.click(f'[data-fx="{fx}"]')
        page.click('#fxStack [data-li="0"]')
        sel = page.locator("#fxLayers .flip-fields select").first
        sel.wait_for(timeout=3000)
        assert page.locator('#fxLayers [data-pk="flip_chance"]').count() == 0   # aus: nur die Auswahl
        options = sel.locator("option").all_inner_texts()
        assert options[0] == "aus" and "Kick" in options and any(o.startswith("Pegel ") for o in options)
        sel.select_option("kick_hit")
        page.wait_for_selector('#fxLayers [data-pk="flip_chance"]', timeout=3000)
        assert page.locator('#fxLayers [data-pk="flip_min"]').count() == 1
        assert page.locator('#fxLayers [data-pk="flip_level"]').count() == 0   # Impuls: keine Schwelle
        page.locator("#fxLayers .flip-fields select").first.select_option("bass")
        page.wait_for_selector('#fxLayers [data-pk="flip_level"]', timeout=3000)
        assert not page.is_hidden("#fxDirty")
    finally:
        page.close()
