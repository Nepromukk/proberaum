"""Mehrfach-Import im Editor: Dateien wählen, Fenster mit Fund und Nachfrage bei gleichem Namen, Übersicht.
Braucht Playwright mit Chromium, sonst übersprungen."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")

from test_fxshape_ui import _post  # noqa: E402
from test_ui_design import DESKTOP, browser, open_page, server  # noqa: E402,F401


def _fx(name):
    return {"name": name, "layers": [{"generator": "gradient", "colors": ["#400080", "#000000"]}]}


def test_import_dialog_asks_on_same_name_and_shows_summary(server, browser):   # noqa: F811
    _post(server + "/api/effects", {"effect": _fx("Import UI Alt")})
    page = open_page(browser, server + "/editor", DESKTOP, "playlists")
    try:
        files = [{"name": "liste.json", "mimeType": "application/json",
                  "buffer": json.dumps([_fx("Import UI Alt"), _fx("Import UI Neu")]).encode()},
                 {"name": "kaputt.json", "mimeType": "application/json", "buffer": b"{"}]
        page.set_input_files("#importFiles", files)
        page.wait_for_selector("#dialog[open]", timeout=5000)
        body = page.inner_text("#dialogBody")
        assert "Effekt „Import UI Neu“" in body and "kaputt.json" in body
        sel = page.locator('#dialogBody select[name^="c"]')
        assert sel.count() == 1 and "gibt es schon" in page.inner_text("#dialogBody label:has(select)")
        sel.select_option("skip")
        assert page.inner_text("#dialogOk") == "2 Einträge importieren"
        page.click("#dialogOk")
        page.wait_for_function("document.querySelector('#dialogTitle').textContent === 'Import fertig'", timeout=5000)
        summary = page.inner_text("#dialogBody")
        assert "1 neu" in summary and "1 übersprungen" in summary and "nicht übernommen" in summary
        assert not page.errors
    finally:
        page.close()
